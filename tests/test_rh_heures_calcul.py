"""
Planning RH › Heures : règles de calcul (app/services/rh_heures.py).

Lancer : python3 tests/test_rh_heures_calcul.py

Chaque attendu est posé à la main. Horaires : matin 5h25–13h (7h15), vendredi
6h40–13h (6h) ; après-midi 13h–20h30 (7h10), vendredi 13h–19h20 (6h).
"""
import sys
from datetime import date, timedelta
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

from app.services.rh_heures import (  # noqa: E402
    Absence, Entree, Horaire, Reglages, calculer_jour, calculer_semaine,
    lundis_du_mois, minutes, minutes_nuit, proposer_recup)

R = Reglages()
KO = []


def check(nom, obtenu, attendu):
    ok = obtenu == attendu
    print(("OK   " if ok else "ECHEC") + f" {nom}" + ("" if ok else f" : obtenu {obtenu!r}, attendu {attendu!r}"))
    if not ok:
        KO.append(nom)


def h(t):
    return minutes(t)


def matin(i):
    return Horaire(h("6:40") if i == 4 else h("5:25"), h("13:00"), 20, "matin")


def aprem(i):
    return Horaire(h("13:00"), h("19:20") if i == 4 else h("20:30"), 20, "après-midi")


JOURNEE = Horaire(h("8:00"), h("16:00"), 60, "journée")
CONTINUE = Horaire(h("8:00"), h("16:00"), 20, "journée continue")
LUNDI = date(2026, 12, 7)


def semaine(poste, pointages, absences=None, recup=None, horaires=None, corriges=None):
    """pointages : {indice du jour: ["5:25", "13:00"]} ; sinon l'horaire exact."""
    entrees = []
    for i in range(7):
        plan = poste(i) if i < 5 else None
        impose = (horaires or {}).get(i)
        hor = impose or plan
        a = (absences or {}).get(i, [])
        if i in pointages:
            pts = [h(x) for x in pointages[i]]
        else:
            pts = [plan.debut, plan.fin] if plan and not a else []
        entrees.append(Entree(jour=LUNDI + timedelta(days=i), pointages=pts, horaire=hor,
                              horaire_impose=bool(impose), normale_min=plan.duree if plan else 0,
                              absences=a, recup_min=(recup or {}).get(i, 0)))
    return calculer_semaine(LUNDI, entrees, R)


CP = Absence("CP", "Congés payés", 1, True)
MAL = Absence("maladie", "Maladie", 1, False)

# ── Horaires ─────────────────────────────────────────────────────
check("matin = 7h15", matin(0).duree, 435)
check("après-midi = 7h10", aprem(0).duree, 430)
check("journée = 7h", JOURNEE.duree, 420)
check("journée continue = 7h40", CONTINUE.duree, 460)
s = semaine(matin, {})
check("semaine du matin = 35h, aucune heure sup", (s.travail, s.hs1, s.hs2), (2100, 0, 0))
s = semaine(lambda i: CONTINUE, {})
check("journée continue : 38h20, 3h20 sup", (s.travail, s.hs1), (2300, 200))

# ── Semaine avec CP ──────────────────────────────────────────────
s = semaine(matin, {5: ["5:00", "11:00"]}, absences={0: [CP]})
check("CP lundi + samedi 6h : base 41h, 6h à 25 %", (s.base_seuil, s.hs1, s.hs2), (2460, 360, 0))
s = semaine(matin, {5: ["5:00", "11:00"]}, absences={0: [MAL]})
check("maladie lundi + samedi 6h : base 33h45, 0 sup", (s.base_seuil, s.hs1), (2025, 0))
s = semaine(matin, {}, absences={i: [CP] for i in range(5)})
check("semaine entière de CP : 0 travail, 0 sup", (s.travail, s.base_seuil, s.hs1), (0, 2100, 0))

# ── Nuit + heures sup ────────────────────────────────────────────
s = semaine(aprem, {0: ["13:00", "22:30"]})
check("22h30 le lundi : 36h40, 1h40 sup", (s.travail, s.hs1), (2200, 100))
check("22h30 le lundi : 1h30 de nuit, cumulée", s.nuit, 90)
s = semaine(matin, {5: ["4:00", "14:00"]})
check("45h : 8h à 25 %, 2h à 50 %, 1h de nuit", (s.hs1, s.hs2, s.nuit), (480, 120, 60))
check("nuit d'un poste 21h–5h", minutes_nuit(h("21:00"), h("5:00") + 1440, R), 480)
check("nuit : 3h–6h = 2h", minutes_nuit(h("3:00"), h("6:00"), R), 120)

# Cas réel, samedi 12/12/2026 : pointé 3:58–12:00, horaire du jour 4h–12h.
s = semaine(matin, {5: ["3:58", "12:00"]}, horaires={5: Horaire(h("4:00"), h("12:00"), 0)})
sam = s.jours[5]
check("samedi 12/12 : 8h sup dont 1h de nuit", (sam.travail, sam.hs, sam.nuit, s.hs1), (480, 480, 60, 480))
check("samedi 12/12 : horaire du jour respecté, rien à vérifier", sam.a_verifier, False)

# ── Récupération ─────────────────────────────────────────────────
s = semaine(aprem, {0: ["13:00", "22:30"]}, recup={0: 120})
check("récup de nuit 2h : ni heure sup ni nuit", (s.hs1, s.nuit, s.recup, s.travail), (0, 0, 120, 2200))
s = semaine(aprem, {0: ["13:00", "22:30"]}, recup={0: 60})
check("récup 1h sur 2h : 20h30–21h30 récupérées, 1h de nuit reste", (s.nuit, s.hs1), (60, 40))
s = semaine(matin, {5: ["4:00", "12:00"]}, recup={5: 150})
check("récup 2,5h un samedi : 5h30 sup, la nuit reste", (s.hs1, s.nuit), (330, 60))
s = semaine(matin, {5: ["4:00", "12:00"]}, recup={5: 480})
check("récup de tout le samedi : 0 sup, 0 nuit", (s.hs1, s.nuit), (0, 0))
j15 = calculer_jour(Entree(date(2026, 12, 15), [h("13:00"), h("18:00")], aprem(1)), R)
check("15/12 fin à 18h : 2h30 de moins", aprem(1).duree - j15.travail, 150)
s = semaine(aprem, {0: ["13:00", "22:30"], 2: ["13:00", "22:30"]})
check("propositions de récup dans l'ordre, au solde près",
      proposer_recup(s.jours, 150), [(LUNDI, 120), (LUNDI + timedelta(days=2), 30)])
# Samedi avant, avance lundi, avance + soir mardi, soir mercredi.
J = [LUNDI + timedelta(days=n) for n in range(6)]
melange = [calculer_jour(Entree(d, [h(a), h(b)], hor, recup_min=rec), R) for d, a, b, hor, rec in (
    (LUNDI - timedelta(days=2), "4:10", "11:00", None, 0), (J[0], "12:00", "20:30", aprem(0), 0),
    (J[1], "12:00", "21:30", aprem(1), 0), (J[2], "13:00", "22:30", aprem(2), 0))]
check("récup : les soirs d'abord", proposer_recup(melange, 180), [(J[1], 60), (J[2], 120)])
check("récup : puis les avances, même jour regroupé", proposer_recup(melange, 300), [(J[1], 120), (J[2], 120), (J[0], 60)])
check("récup : le samedi en dernier", proposer_recup(melange, 330)[-1], (LUNDI - timedelta(days=2), 30))
deja = calculer_jour(Entree(J[1], [h("12:00"), h("21:30")], aprem(1), recup_min=60), R)
check("récup déjà validée : le soir est pris, reste l'avance", proposer_recup([deja, melange[3]], 180), [(J[2], 120), (J[1], 60)])

sam = calculer_jour(Entree(LUNDI + timedelta(days=5), [h("3:58"), h("12:00")], Horaire(h("4:00"), h("12:00"), 0),
                           horaire_impose=True), R)
check("samedi à l'horaire saisi : proposable en récupération", proposer_recup([sam], 480), [(sam.jour, 480)])

# ── Arrondi ──────────────────────────────────────────────────────


def jour(pts, hor=None, **k):
    return calculer_jour(Entree(LUNDI, [h(x) for x in pts], hor or matin(0), **k), R)


j = jour(["5:05", "13:20"])
check("20 min d'écart : ramené à l'horaire", (j.debut, j.fin, j.a_verifier), (h("5:25"), h("13:00"), False))
j = jour(["5:04", "13:00"])
check("21 min d'avance : comptée à l'heure prévue", (j.debut, j.travail, j.a_verifier), (h("5:25"), 435, False))
j = jour(["5:25", "13:21"])
check("21 min après la fin : heure réelle, à vérifier", (j.fin, j.travail, j.a_verifier), (h("13:21"), 456, True))
j = jour(["4:41", "13:00"])
check("44 min d'avance : pas comptées", (j.debut, j.nuit, j.a_verifier), (h("5:25"), 0, False))
j = jour(["11:51", "20:35"], aprem(0))
check("11h51 pour 13h : une heure en plus, à vérifier", (j.debut, j.travail, j.motifs),
      (h("12:00"), aprem(0).duree + 60, ["Arrivée 11:51, comptée à 12:00, prévu 13:00"]))
j = jour(["12:04", "20:35"], aprem(0))
check("12h04 pour 13h : pointé après midi, compté à 12h30", (j.debut, j.travail), (h("12:30"), aprem(0).duree + 30))
j = jour(["12:00", "20:35"], aprem(0))
check("12h00 pile pour 13h : compté à 12h", j.debut, h("12:00"))
j = jour(["3:50", "13:00"])
check("3h50 pour 5h25 : comptée à 4h, 1h de nuit", (j.debut, j.nuit), (h("4:00"), 60))
j = jour(["3:50", "13:40"], horaire_impose=True)
check("horaire du jour saisi : rien n'est compté en dehors", (j.debut, j.fin, j.a_verifier), (h("5:25"), h("13:00"), False))
j = jour(["6:10", "12:10"], horaire_impose=True)
check("horaire du jour saisi : le temps manquant reste manquant", (j.debut, j.fin), (h("6:10"), h("12:10")))
j = jour(["5:46", "13:00"])
check("21 min de retard : heure réelle, à vérifier", (j.debut, j.a_verifier), (h("5:46"), True))

# ── Doublons et manquants ────────────────────────────────────────
j = jour(["5:02", "5:10", "13:28"])   # cas réel du 10/12 : le logiciel comptait 0h08
check("doublon : premier et dernier pointage, 5h25 à 13h28 moins la pause", (j.travail, j.a_verifier), (463, True))
check("doublon : motif lisible", j.motifs[0], "Pointage en double : 5:02 et 5:10")
j = jour(["5:25"])
check("un seul pointage : manquant, 0h", (j.travail, j.a_verifier, j.motifs), (0, True, ["Pointage manquant"]))
j = jour([])
check("aucun pointage un jour prévu", (j.a_verifier, j.motifs), (True, ["Aucun pointage"]))
j = jour([], clos=False)
check("jour à venir : rien à vérifier", j.a_verifier, False)
j = jour(["8:00", "12:00", "13:00", "16:00"], JOURNEE)
check("pause pointée de 1h : pas déduite deux fois", (j.travail, j.a_verifier), (420, False))
j = jour(["8:00", "12:00", "13:30", "16:00"], JOURNEE)
check("pause pointée de 1h30 : déduite en entier", j.travail, 390)
j = jour(["5:02", "13:28"], verifie=True)
check("jour vérifié : plus à vérifier, heures gardées", (j.travail, j.a_verifier), (463, False))
j = jour(["5:02"], corrige=(h("5:25"), h("13:00")))
check("correction : prise telle quelle", (j.travail, j.a_verifier), (435, False))

# ── Horaire différent du planning ────────────────────────────────
j = calculer_jour(Entree(date(2026, 12, 21), [h("7:46"), h("15:55")], aprem(0)), R, [matin(0), aprem(0), JOURNEE])
check("horaire journée reconnu, à vérifier", (j.horaire_propose, j.travail, j.a_verifier), ("journée", 420, True))
j = calculer_jour(Entree(date(2026, 12, 25), [], matin(4), ferie="Noël"), R)
check("férié non pointé : rien à vérifier", (j.travail, j.a_verifier), (0, False))

# ── Semaine à cheval ─────────────────────────────────────────────
check("décembre 2026 : semaines 49 à 52", [d.isocalendar()[1] for d in lundis_du_mois(2026, 12)], [49, 50, 51, 52])
check("la semaine 53 compte en janvier", lundis_du_mois(2027, 1)[0], date(2026, 12, 28))

print()
if KO:
    print(f"{len(KO)} échec(s)")
    sys.exit(1)
print("Tous les tests passent.")
