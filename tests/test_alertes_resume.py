"""
Résumé d'une alerte validée dans MyProd › Saisies (11/12/2026).

La colonne Commentaire alignait toutes les réponses (« Conforme · Conforme ·
Conforme… »). Elle dit désormais : le verdict, les défauts, les mesures.

Lancer : python3 tests/test_alertes_resume.py
"""
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

import database  # noqa: E402,F401  — d'abord, toujours (CLAUDE.md)
from app.services.alertes_statistiques import resume_validation  # noqa: E402

FAIL = []


def verif(cond, msg):
    print(("ok   " if cond else "KO   ") + msg)
    if not cond:
        FAIL.append(msg)


def choix(label, nc=("Non conforme",), reponses=("Conforme", "Non conforme")):
    return {"type": "choice", "label": label, "responses": list(reponses), "nc_responses": list(nc)}


ITEMS = [
    choix("Impression"),
    choix("Encre", nc=("Coulure", "Manque")),
    {"type": "value", "label": "Pesée", "unit": "g"},
    {"type": "value", "label": "Release", "min": 5, "max": 20, "out_of_range_is_nc": True},
    choix("Échantillon dans le dossier", nc=("Non fait",), reponses=("Fait", "Non fait")),
]

r = resume_validation(ITEMS, {"0": ["Conforme"], "1": ["Conforme"], "2": ["19.4", "19.8", "20.1", "19.3"],
                              "3": "12", "4": ["Fait"]})
verif(r["verdict"] == "conforme", "tout conforme : verdict conforme")
verif(r["defauts"] == [], "tout conforme : aucun défaut")
verif(r["mesures"] == ["Pesée 19,3–20,1 g", "Release 12"], "mesures : fourchette et valeur seule")

r = resume_validation(ITEMS, {"0": ["Non conforme"], "0_comment": "traces de rouge",
                              "1": ["Coulure"], "2": ["20"], "3": "25", "4": ["Non fait"]})
verif(r["verdict"] == "non_conforme", "un défaut : verdict non conforme")
verif(r["defauts"] == ["Impression : traces de rouge", "Encre (Coulure)", "Release hors tolérance",
                       "Échantillon dans le dossier (Non fait)"], "défauts nommés, réponse précise et commentaire")
verif(r["mesures"] == ["Pesée 20 g", "Release 25"], "les mesures restent affichées")

r = resume_validation(ITEMS, {})
verif(r == {"verdict": "conforme", "defauts": [], "mesures": []}, "questions sans réponse (masquées) ignorées")

print()
print("ÉCHECS : " + str(len(FAIL)) if FAIL else "Tout est bon.")
sys.exit(1 if FAIL else 0)
