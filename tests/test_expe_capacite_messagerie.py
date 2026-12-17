"""
MyExpé — capacité d'un transporteur et type d'envoi proposé pour un départ.

Ce que ce test verrouille :

- la liste des transporteurs dit jusqu'où va la grille messagerie À LA
  PALETTE de chacun ; une grille au mètre plancher, une grille inactive ou
  une grille d'affrètement n'y entrent pas ;
- le type d'envoi proposé n'a plus de seuil écrit dans le code : messagerie
  tant qu'une grille à la palette couvre le nombre de palettes, dans la
  limite de la capacité du transporteur, affrètement au-delà ;
- un transporteur inactif ou hors messagerie ne compte pas ;
- tant que la liste n'est pas chargée, on garde le type demandé.

Lancer : python3 tests/test_expe_capacite_messagerie.py
"""

import _base_temporaire  # noqa: F401  — base jetable, avant tout le reste

import database  # noqa: E402,F401  — toujours avant tout app.*
import json  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402

from database import get_db  # noqa: E402
from app.routers import expe_departs as R  # noqa: E402

ECHECS = []


def check(label, obtenu, attendu=True):
    ok = obtenu == attendu
    print(("ok   " if ok else "KO   ") + label.ljust(64)
          + ("" if ok else f"{obtenu!r}   attendu {attendu!r}"))
    if not ok:
        ECHECS.append(label)


# ─── Route : jusqu'où va la grille messagerie à la palette ───────────
with get_db() as conn:
    conn.execute("DELETE FROM expe_tarifs")
    conn.execute("DELETE FROM expe_transporteurs")

    def trp(nom, palette_max=None, messagerie=1, actif=1):
        return conn.execute(
            """INSERT INTO expe_transporteurs
                 (nom, zone_france, zone_messagerie, zone_affretement,
                  palette_max, accepte_palette, accepte_poids, actif, created_at)
               VALUES (?,1,?,1,?,1,1,?,'2026-12-17T09:00:00')""",
            (nom, messagerie, palette_max, actif),
        ).lastrowid

    def grille(tid, base, tmax, type_envoi="messagerie", actif=1):
        conn.execute(
            """INSERT INTO expe_tarifs
                 (transporteur_id, type_envoi, base_calcul, zone_type,
                  zone_valeur, tranche_min, tranche_max, prix, unite, actif)
               VALUES (?,?,?,'departement','59',?,?,100,'forfait',?)""",
            (tid, type_envoi, base, tmax - 1, tmax, actif),
        )

    coupe = trp("Coupe", palette_max=8)
    xpo = trp("XPO")
    coquelle = trp("Coquelle", palette_max=33)
    for n in range(1, 6):
        grille(coupe, "palette", n)
    for n in range(1, 7):
        grille(xpo, "palette", n)
    grille(xpo, "palette", 20, actif=0)          # ancienne grille, inactive
    grille(xpo, "palette", 15, type_envoi="affretement")
    grille(coquelle, "metre_plancher", 13.2)     # camion complet au MP
    conn.commit()

R._require_expe = lambda request: None
liste = {t["nom"]: t for t in R.list_transporteurs(None)}
check("Coupé : grille palette jusqu'à 5", liste["Coupe"]["messagerie_grille_palettes_max"], 5.0)
check("XPO : ni grille inactive ni affrètement", liste["XPO"]["messagerie_grille_palettes_max"], 6.0)
check("Coquelle : le mètre plancher ne compte pas", liste["Coquelle"]["messagerie_grille_palettes_max"], None)
check("capacité renvoyée telle quelle", liste["Coupe"]["palette_max"], 8)


# ─── Écran : type d'envoi proposé ───────────────────────────────────
NODE = shutil.which("node")
if not NODE:
    print("--   node absent : partie écran non jouée")
else:
    from app.web.expe_assets import EXPE_COMPARATEUR_JS

    debut = EXPE_COMPARATEUR_JS.index("function expeSeuilPalettesMessagerie")
    fin = EXPE_COMPARATEUR_JS.index("async function ouvrirComparateurDepuisDepart")
    fonctions = EXPE_COMPARATEUR_JS[debut:fin]

    def type_envoi(liste_trp, nb, defaut=None):
        script = (
            "const T={list:" + json.dumps(liste_trp) + "};\n" + fonctions
            + "\nprocess.stdout.write(JSON.stringify(["
            + "expeSeuilPalettesMessagerie(),"
            + "expeTypeEnvoiPourPalettes(" + json.dumps(nb) + "," + json.dumps(defaut) + ")]));"
        )
        out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True)
        return json.loads(out.stdout)

    base = [
        {"actif": 1, "zone_messagerie": 1, "palette_max": 8, "messagerie_grille_palettes_max": 5},
        {"actif": 1, "zone_messagerie": 1, "palette_max": None, "messagerie_grille_palettes_max": 6},
        {"actif": 1, "zone_messagerie": 1, "palette_max": 33, "messagerie_grille_palettes_max": None},
    ]
    check("seuil = grille la plus haute (XPO, 6)", type_envoi(base, 6)[0], 6)
    check("6 palettes : messagerie", type_envoi(base, 6)[1], "messagerie")
    check("7 palettes : affrètement", type_envoi(base, 7)[1], "affretement")
    check("poids seul : type demandé", type_envoi(base, 0, "ramasse")[1], "ramasse")
    check("sous le seuil, un départ en affrètement le reste",
          type_envoi(base, 3, "affretement")[1], "affretement")

    grilles_a_8 = [dict(t) for t in base]
    grilles_a_8[0]["messagerie_grille_palettes_max"] = 8
    check("grille Coupé à 8 : 8 palettes en messagerie", type_envoi(grilles_a_8, 8)[1], "messagerie")

    capacite_basse = [dict(t) for t in grilles_a_8]
    capacite_basse[0]["palette_max"] = 5
    capacite_basse[1]["actif"] = 0
    check("la capacité borne la grille", type_envoi(capacite_basse, 6), [5, "affretement"])

    hors_messagerie = [dict(t, zone_messagerie=0) for t in base]
    check("aucun transporteur de messagerie : affrètement", type_envoi(hors_messagerie, 2)[1], "affretement")
    check("liste pas chargée : type demandé", type_envoi([], 12)[1], "messagerie")


print()
if ECHECS:
    print(f"{len(ECHECS)} échec(s).")
    raise SystemExit(1)
print("Tout est vert.")
