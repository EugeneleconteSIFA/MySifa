"""
Planning › OF et fiches : ce que la bande dit de chaque dossier.

Ce que le test verrouille :
- le créneau du planning porte `ft_id`, l'identifiant de la fiche technique
  retrouvée par la jointure de la timeline (None quand aucune ne correspond) ;
- `pcoVue` (static/planning_controle_of.js), rejouée avec node : OF et fiche
  reliés → vert ; l'un des deux manque → rouge ; OF et fiche en désaccord →
  orange, ou rouge quand l'OF vise un autre produit.

Lancer : python3 tests/test_planning_controle_of.py
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))
os.chdir(RACINE)

FAIL = []


def check(label, got, expected):
    ok = got == expected
    print(("ok   " if ok else "KO   ") + label.ljust(60) + f"{got!r}"
          + ("" if ok else f"   attendu {expected!r}"))
    if not ok:
        FAIL.append(label)


# ── Le créneau porte l'identifiant de la fiche ─────────────────────────
from app.routers.planning import _slot_payload  # noqa: E402

base = {"id": 1, "reference": "R", "client": "C", "description": "", "format_l": 1,
        "format_h": 1, "duree_heures": 1.0, "notes": "", "statut": "attente",
        "of_import_id": 7}
check("ft_id relu de la jointure", _slot_payload({**base, "_ft_id": 42}, "2026-12-07T06:00:00",
                                                  "2026-12-07T08:00:00")["ft_id"], 42)
check("ft_id absent : None", _slot_payload(base, "2026-12-07T06:00:00",
                                           "2026-12-07T08:00:00")["ft_id"], None)

# ── La vue, rejouée avec node ──────────────────────────────────────────
CAS = [
    ("relié et d'accord", {"has_of": True, "of_numero": "9932996", "ft_id": 3},
     ["ok", "OF 9932996 · fiche ✓", "ok", "ok"]),
    ("OF non relié", {"has_of": False, "ft_id": 3},
     ["manque", "OF non relié · fiche ✓", "manque", "ok"]),
    ("fiche introuvable", {"has_of": True, "of_numero": "1", "ft_id": None},
     ["manque", "OF 1 · fiche introuvable", "ok", "manque"]),
    ("ni l'un ni l'autre", {"has_of": False, "ft_id": None},
     ["manque", "ni OF ni fiche", "manque", "manque"]),
    ("désaccord", {"has_of": True, "ft_id": 3, "fiche_ecart": {"champs": ["Laize", "Support"]}},
     ["juste", "OF ≠ fiche : Laize, Support", "juste", "juste"]),
    ("autre produit", {"has_of": True, "ft_id": 3, "fiche_ecart": {"autre_produit": True}},
     ["manque", "OF d'un autre produit que la fiche", "manque", "manque"]),
]

if not shutil.which("node"):
    print("node absent : la vue n'est pas rejouée")
else:
    script = (
        "const {pcoVue}=require(%s);const cas=%s;"
        "console.log(JSON.stringify(cas.map(s=>{const v=pcoVue(s);return [v.cls,v.txt,v.etatOf,v.etatFiche];})));"
        % (json.dumps(str(RACINE / "static" / "planning_controle_of.js")),
           json.dumps([c[1] for c in CAS], ensure_ascii=False))
    )
    sortie = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    for (label, _, attendu), got in zip(CAS, json.loads(sortie.stdout)):
        check("vue : " + label, got, attendu)

print()
print("ÉCHECS :", FAIL if FAIL else "aucun")
sys.exit(1 if FAIL else 0)
