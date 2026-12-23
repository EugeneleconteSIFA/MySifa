"""
Calcul des heures pour la paie — règles seules, sans base ni HTTP.

Toutes les durées sont en minutes entières. Une heure est un nombre de minutes
depuis minuit du jour travaillé ; elle dépasse 1440 quand le poste passe minuit.

Règles (Eugène, 23/12/2026) :
- pointage à `tolerance_min` ou moins de l'horaire prévu : ramené à l'horaire ;
  au-delà, heure réelle et jour « à vérifier » ;
- arrivée en avance de moins de `avance_min` : comptée à l'heure prévue. Au-delà,
  c'est du travail en plus : comptée à la demi-heure qui suit le pointage, « à vérifier » ;
- horaire du jour saisi par un responsable : le temps pointé en dehors ne compte pas ;
- doublon, pointage manquant : « à vérifier » ;
- heures sup par semaine civile, au-delà de seuil1 (taux 1) puis seuil2 (taux 2) ;
  les CP comptent dans le seuil, la maladie non ;
- la majoration de nuit se cumule avec celle des heures sup ;
- une heure de récupération n'est ni une heure sup ni une heure de nuit ;
- dépassements proposés en récupération : soirs, puis avances, puis samedis ;
- une semaine à cheval compte dans le mois où elle se termine.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Dict, List, Optional, Tuple

JOUR_MIN = 1440
# Un horaire connu est proposé à la place de celui du planning quand il colle
# mieux aux pointages d'au moins ce total (arrivée + départ).
GAIN_HORAIRE_MIN = 120
# Une vraie avance compte à partir de la demi-heure suivante : 11h51 vaut 12h, 12h04 vaut 12h30.
PAS_AVANCE_MIN = 30


@dataclass
class Reglages:
    tolerance_min: int = 20
    avance_min: int = 45
    doublon_min: int = 15
    seuil1_min: int = 35 * 60
    seuil2_min: int = 43 * 60
    taux1_pct: float = 25.0
    taux2_pct: float = 50.0
    nuit_debut: int = 21 * 60
    nuit_fin: int = 5 * 60
    taux_nuit_pct: Optional[float] = None
    jour_reference_min: int = 7 * 60
    feries_dans_seuil: bool = False


@dataclass
class Horaire:
    debut: int
    fin: int
    pause: int = 20
    libelle: str = ""

    def __post_init__(self):
        if self.fin <= self.debut:
            self.fin += JOUR_MIN

    @property
    def duree(self) -> int:
        return max(0, self.fin - self.debut - self.pause)


@dataclass
class Absence:
    code: str
    libelle: str = ""
    part: float = 1.0            # 1 = journée, 0.5 = demi-journée
    compte_seuil: bool = False


@dataclass
class Entree:
    """Ce qu'on sait d'un jour avant calcul."""
    jour: date
    pointages: List[int] = field(default_factory=list)
    horaire: Optional[Horaire] = None
    horaire_impose: bool = False          # horaire du jour saisi : pas de proposition
    # Durée normale du jour d'après le planning. Un horaire du jour saisi change
    # l'arrondi et la pause, pas cette référence : ce qui la dépasse reste un dépassement.
    normale_min: Optional[int] = None
    corrige: Optional[Tuple[int, int]] = None   # arrivée, départ corrigés
    absences: List[Absence] = field(default_factory=list)
    ferie: str = ""
    recup_min: int = 0
    verifie: bool = False
    clos: bool = True                     # faux : jour en cours ou à venir


@dataclass
class Jour:
    jour: date
    debut: Optional[int] = None
    fin: Optional[int] = None
    pause: int = 0
    travail: int = 0
    prevu: int = 0
    exces: int = 0               # au-delà de l'horaire du jour, récupération déduite
    recup: int = 0
    recup_possible: int = 0      # dépassement brut, proposable en récupération
    nuit: int = 0
    seuil_absence: int = 0       # minutes d'absence comptées dans le seuil
    hs: int = 0                  # heures sup de la semaine rattachées à ce jour
    horaire: Optional[Horaire] = None
    horaire_propose: str = ""
    absences: List[Absence] = field(default_factory=list)
    ferie: str = ""
    motifs: List[str] = field(default_factory=list)
    a_verifier: bool = False


# ── Outils ───────────────────────────────────────────────────────

def hhmm(m: Optional[int]) -> str:
    if m is None:
        return ""
    m %= JOUR_MIN
    return f"{m // 60}:{m % 60:02d}"


def duree_txt(m: int) -> str:
    signe = "-" if m < 0 else ""
    m = abs(int(m))
    return f"{signe}{m // 60}h{m % 60:02d}"


def minutes(txt) -> Optional[int]:
    try:
        h, m = str(txt).strip().replace("h", ":").split(":")[:2]
        h, m = int(h), int(m or 0)
    except (ValueError, AttributeError):
        return None
    return h * 60 + m if 0 <= h <= 23 and 0 <= m <= 59 else None


def _recouvrement(a: int, b: int, c: int, d: int) -> int:
    return max(0, min(b, d) - max(a, c))


def minutes_nuit(debut: int, fin: int, r: Reglages) -> int:
    """Minutes de [debut, fin] dans la plage de nuit, minuit compris."""
    longueur = (r.nuit_fin - r.nuit_debut) % JOUR_MIN
    return sum(_recouvrement(debut, fin, k * JOUR_MIN + r.nuit_debut,
                             k * JOUR_MIN + r.nuit_debut + longueur) for k in range(-1, 3))


def _grouper(points: List[int], ecart: int) -> List[List[int]]:
    """Regroupe les pointages rapprochés : un groupe de plusieurs = un doublon."""
    groupes: List[List[int]] = []
    for p in points:
        if groupes and p - groupes[-1][-1] < ecart:
            groupes[-1].append(p)
        else:
            groupes.append([p])
    return groupes


def _choisir_horaire(e: Entree, debut: int, fin: int, connus: List[Horaire],
                     tol: int) -> Tuple[Optional[Horaire], str]:
    """Horaire à appliquer, et le libellé de celui proposé s'il diffère du planning."""
    if e.horaire is None or e.horaire_impose:
        return e.horaire, ""

    def ecart(h: Horaire) -> int:
        return abs(debut - h.debut) + abs(fin - h.fin)
    actuel = ecart(e.horaire)
    if actuel <= 2 * tol or not connus:
        return e.horaire, ""
    mieux = min(connus, key=ecart)
    if actuel - ecart(mieux) >= GAIN_HORAIRE_MIN:
        return mieux, mieux.libelle or f"{hhmm(mieux.debut)}–{hhmm(mieux.fin)}"
    return e.horaire, ""


def _nuit_hors_recup(debut: int, fin: int, h: Optional[Horaire], recup: int, r: Reglages) -> int:
    """Heures de nuit, celles de la récupération retirées.

    La récupération se prend sur le dépassement, au plus près de l'horaire du
    jour : d'abord juste après la fin prévue, puis juste avant le début prévu.
    Ce qui reste, ou un jour sans horaire (samedi), sur les dernières heures.
    """
    nuit = minutes_nuit(debut, fin, r)
    reste, butee = recup, fin
    if h is not None and reste > 0:
        butee = min(fin, max(h.fin, debut))
        apres = min(reste, max(0, fin - max(h.fin, debut)))
        if apres:
            d = max(h.fin, debut)
            nuit -= minutes_nuit(d, d + apres, r)
            reste -= apres
        avant = min(reste, max(0, min(h.debut, fin) - debut))
        if avant:
            f = min(h.debut, fin)
            nuit -= minutes_nuit(f - avant, f, r)
            reste -= avant
            debut = min(h.debut, fin)
    if reste > 0 and butee > debut:
        nuit -= minutes_nuit(max(debut, butee - reste), butee, r)
    return max(0, nuit)


# ── Un jour ──────────────────────────────────────────────────────

def calculer_jour(e: Entree, r: Reglages, connus: Optional[List[Horaire]] = None) -> Jour:
    j = Jour(jour=e.jour, absences=list(e.absences), ferie=e.ferie, horaire=e.horaire)
    ouvre = e.jour.weekday() < 5
    part_absente = min(1.0, sum(a.part for a in e.absences))
    prevu = e.normale_min if e.normale_min is not None else (e.horaire.duree if e.horaire else 0)
    chome = bool(e.ferie)

    # Absences dans le seuil : la durée prévue ce jour-là, sinon le jour de référence.
    if ouvre and not chome:
        base = prevu or r.jour_reference_min
        j.seuil_absence = round(sum(a.part * base for a in e.absences if a.compte_seuil))
    elif ouvre and chome and r.feries_dans_seuil:
        j.seuil_absence = prevu or r.jour_reference_min
    j.prevu = 0 if chome else round(prevu * (1 - part_absente))

    points = sorted(set(e.pointages))
    if e.corrige:
        debut, fin = e.corrige
        if fin <= debut:
            fin += JOUR_MIN
        j.debut, j.fin = debut, fin
        j.pause = e.horaire.pause if e.horaire else 0
    elif not points:
        if e.clos and j.prevu > 0:
            j.motifs.append("Aucun pointage")
    else:
        groupes = _grouper(points, r.doublon_min)
        if any(len(g) > 1 for g in groupes) and not e.horaire_impose:
            j.motifs.append("Pointage en double : " + ", ".join(
                " et ".join(hhmm(p) for p in g) for g in groupes if len(g) > 1))
        if len(groupes) == 1:
            j.debut = points[0]
            if e.clos:
                j.motifs.append("Pointage manquant")
        else:
            brut_debut, brut_fin = points[0], points[-1]
            h, propose = _choisir_horaire(e, brut_debut, brut_fin, connus or [], r.tolerance_min)
            if propose:
                j.horaire_propose = propose
                j.motifs.append(f"Pointages proches de l'horaire {propose}, différent du planning")
            j.horaire = h
            j.debut, j.fin = brut_debut, brut_fin
            if h is None:
                j.motifs.append("Aucun horaire prévu")
            else:
                j.pause = h.pause
                for nom, cle, prevue in (("Arrivée", "debut", h.debut), ("Départ", "fin", h.fin)):
                    reel = getattr(j, cle)
                    avance = prevue - reel if cle == "debut" else 0
                    hors_horaire = avance > 0 if cle == "debut" else reel > prevue
                    if abs(reel - prevue) <= r.tolerance_min or 0 < avance < r.avance_min \
                            or (e.horaire_impose and hors_horaire):
                        setattr(j, cle, prevue)
                    elif avance > 0:
                        j.debut = min(prevue, -(-reel // PAS_AVANCE_MIN) * PAS_AVANCE_MIN)
                        j.motifs.append(f"Arrivée {hhmm(reel)}, comptée à {hhmm(j.debut)}, prévu {hhmm(prevue)}")
                    else:
                        j.motifs.append(f"{nom} {hhmm(reel)}, prévu {hhmm(prevue)}")
            if len(groupes) % 2:
                j.motifs.append("Nombre de pointages impair")
            else:
                # Pause pointée (4 pointages) plus longue que la pause prévue : c'est elle qui compte.
                pointee = sum(groupes[i + 1][0] - groupes[i][-1] for i in range(1, len(groupes) - 1, 2))
                j.pause = max(j.pause, pointee)

    if j.debut is not None and j.fin is not None and j.fin > j.debut:
        j.travail = max(0, j.fin - j.debut - j.pause)
        if chome:
            j.motifs.append("Travail un jour férié")
        elif part_absente >= 1:
            j.motifs.append("Pointage pendant une absence")
        # Un samedi est en plus de la semaine, même quand son horaire est saisi.
        attendu = 0 if e.jour.weekday() >= 5 else j.prevu
        j.recup_possible = max(0, j.travail - attendu)
        j.recup = min(max(0, e.recup_min), j.travail)
        j.exces = max(0, j.recup_possible - j.recup)
        j.nuit = min(_nuit_hors_recup(j.debut, j.fin, j.horaire, j.recup, r), j.travail - j.recup)
        if e.recup_min > j.travail:
            j.motifs.append("Récupération supérieure aux heures du jour")
    elif e.recup_min:
        j.motifs.append("Récupération sans heures travaillées")

    # Un jour non terminé n'est pas une anomalie.
    j.a_verifier = bool(j.motifs) and e.clos and not e.verifie and not e.corrige
    return j


# ── Une semaine ──────────────────────────────────────────────────

@dataclass
class Semaine:
    lundi: date
    jours: List[Jour]
    travail: int = 0
    base_seuil: int = 0
    hs1: int = 0
    hs2: int = 0
    nuit: int = 0
    recup: int = 0

    @property
    def numero(self) -> int:
        return self.lundi.isocalendar()[1]

    @property
    def dimanche(self) -> date:
        return self.lundi + timedelta(days=6)

    @property
    def mois(self) -> Tuple[int, int]:
        """Mois de paie : celui où la semaine se termine."""
        return self.dimanche.year, self.dimanche.month


def _repartir_hs(jours: List[Jour], total: int) -> None:
    """Rattache les heures sup de la semaine à des jours, pour la fiche.

    D'abord aux jours qui dépassent leur horaire, du dernier au premier : les
    premiers dépassements comblent un éventuel manque sous le seuil. Le reste
    (horaire prévu lui-même au-delà du seuil) va aux derniers jours travaillés.
    """
    reste = total
    for j in reversed(jours):
        pris = min(reste, j.exces)
        j.hs = pris
        reste -= pris
    for j in reversed(jours):
        if reste <= 0:
            break
        pris = min(reste, max(0, j.travail - j.recup - j.hs))
        j.hs += pris
        reste -= pris


def calculer_semaine(lundi: date, entrees: List[Entree], r: Reglages,
                     connus: Optional[Dict[int, List[Horaire]]] = None) -> Semaine:
    """`connus` : horaires connus par jour de semaine (0 = lundi)."""
    jours = [calculer_jour(e, r, (connus or {}).get(e.jour.weekday())) for e in entrees]
    s = Semaine(lundi=lundi, jours=jours)
    s.travail = sum(j.travail for j in jours)
    s.recup = sum(j.recup for j in jours)
    s.nuit = sum(j.nuit for j in jours)
    s.base_seuil = s.travail - s.recup + sum(j.seuil_absence for j in jours)
    # Une absence rapproche du seuil, elle ne se paie pas en heures sup.
    hs = min(max(0, s.base_seuil - r.seuil1_min), s.travail - s.recup)
    s.hs1 = min(hs, max(0, r.seuil2_min - r.seuil1_min))
    s.hs2 = hs - s.hs1
    _repartir_hs(jours, hs)
    return s


# ── Un mois ──────────────────────────────────────────────────────

def lundis_du_mois(annee: int, mois: int) -> List[date]:
    """Lundis des semaines qui se terminent dans le mois."""
    d = date(annee, mois, 1)
    dim = d + timedelta(days=6 - d.weekday())
    out = []
    while (dim.year, dim.month) == (annee, mois):
        out.append(dim - timedelta(days=6))
        dim += timedelta(days=7)
    return out


def dernier_jour(annee: int, mois: int) -> date:
    return (date(annee + (mois == 12), mois % 12 + 1, 1)) - timedelta(days=1)


def _parts_recup(j: Jour) -> Tuple[int, int, int]:
    """Dépassement encore libre d'un jour : (soir, avance, reste).

    Le week-end entier va dans le reste. Une récupération déjà validée ce jour-là
    a pris le soir d'abord, puis l'avance.
    """
    total = j.recup_possible
    if j.horaire_propose and j.horaire:
        # Créneau changé : l'écart entre deux horaires n'est pas un dépassement.
        total = min(total, j.travail - j.horaire.duree)
    total = max(0, total)
    soir = avance = 0
    if j.horaire and j.jour.weekday() < 5 and j.debut is not None and j.fin is not None:
        soir = min(total, max(0, j.fin - j.horaire.fin))
        avance = min(total - soir, max(0, j.horaire.debut - j.debut))
    parts, pris = [], j.recup
    for p in (soir, avance, total - soir - avance):
        parts.append(max(0, p - pris))
        pris = max(0, pris - p)
    return parts[0], parts[1], parts[2]


def proposer_recup(jours: List[Jour], solde: int) -> List[Tuple[date, int]]:
    """Dépassements du mois à proposer en récupération, un total par jour.

    Ordre (Eugène, 23/12/2026) : les soirs finis plus tard, puis les arrivées en
    avance, puis les samedis ; par date dans chaque groupe.
    """
    tries = sorted(jours, key=lambda x: x.jour)
    parts = {j.jour: _parts_recup(j) for j in tries}
    out: Dict[date, int] = {}
    for rang in range(3):
        for j in tries:
            pris = min(parts[j.jour][rang], solde)
            if pris > 0:
                out[j.jour] = out.get(j.jour, 0) + pris
                solde -= pris
    return list(out.items())
