"""
Planning › Stock matière : stock libre des bobines au passage de chaque dossier.

Ce que le test verrouille :
- les dossiers sont servis dans l'ordre du planning, toutes machines
  confondues : le second dossier sur une bobine voit le stock laissé par le
  premier, même s'il tourne sur une autre machine ;
- les états : ok (reste au moins une bobine), juste (moins d'une bobine),
  manque (stock libre négatif) ;
- une laize jamais rentrée en stock vaut zéro, pas « inconnu » ;
- un dossier déjà déstocké n'est plus compté ;
- la recherche trouve une matière par plusieurs mots, sans accents, et donne
  par laize le stock, le réservé et le libre ;
- les achats à venir (miroir RVGI) : reste à recevoir = commandé − reçu, une
  partielle sans réception et une ligne dormante sont écartées, l'article
  rejoint sa matière par le triplet (code1, code2, type) ; la recherche les
  porte par laize, sans toucher au stock libre.

Lancer : python3 tests/test_planning_stock_matiere.py
"""

import os
import sqlite3
import sys
import tempfile
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))
os.chdir(RACINE)
os.environ["DB_PATH"] = tempfile.NamedTemporaryFile(suffix=".db", delete=False).name
os.environ["ERP_MIRROR_DB"] = os.environ["DB_PATH"] + ".absent"
import database  # noqa: F401,E402  — le shim d'abord
from database import get_db  # noqa: E402
from app.services import planning_stock_matiere as psm  # noqa: E402

FAIL = []


def check(label, got, expected):
    ok = got == expected
    print(("ok   " if ok else "KO   ") + label.ljust(64) + f"{got!r}"
          + ("" if ok else f"   attendu {expected!r}"))
    if not ok:
        FAIL.append(label)


with get_db() as c:
    def matiere(des, ml=3000):
        return c.execute(
            """INSERT INTO matieres_premieres (categorie, reference, designation, actif, is_europe,
                                               prix_par_laize, suivi_bobine, metres_lineaires_par_bobine)
               VALUES ('frontal', ?, ?, 1, 0, 0, 0, ?)""", (des.upper()[:20], des, ml)).lastrowid

    def laize(mm):
        return c.execute(
            "INSERT INTO mp_laizes (valeur_mm, label, ordre, actif, created_at) VALUES (?, ?, 0, 1, '2026-12-01')",
            (mm, f"{mm} mm")).lastrowid

    def machine(nom):
        return c.execute("INSERT INTO machines (nom, code) VALUES (?, ?)", (nom, nom.upper().replace(" ", ""))).lastrowid

    def dossier(mid, ref, start, metrage, lz, mat, destock="todo", lz_planning=None, lz_fiche=None):
        of = c.execute(
            """INSERT INTO of_imports (of_numero, metrage, laize, qte_etiquettes, matiere_ref_id, matiere)
               VALUES (?, ?, ?, 1000, ?, 'x')""", (ref, metrage, lz, mat)).lastrowid
        c.execute(
            """INSERT INTO fiches_techniques (reference, ref_produit_norm, support, support_ref_id, laize)
               VALUES (?, ?, 'Vélin', ?, ?)""", ("P-" + ref, "p-" + ref.lower(), mat, lz_fiche or lz))
        return c.execute(
            """INSERT INTO planning_entries (machine_id, reference, numero_of, statut, planned_start,
                                             position, of_import_id, destockage, client,
                                             ref_produit, ref_produit_norm, laize)
               VALUES (?, ?, ?, 'attente', ?, 0, ?, ?, 'Client test', ?, ?, ?)""",
            (mid, ref, ref, start, of, destock, "P-" + ref, "p-" + ref.lower(), lz_planning)).lastrowid

    VELIN = matiere("Test Vélin 80 g/m²")
    PP = matiere("Test PP blanc 60")
    L330, L410 = laize(330), laize(410)
    # Vélin 410 : 3 bobines de 3 000 m = 9 000 m. Vélin 330 : rien en stock.
    c.execute("INSERT INTO mp_stock_laize (matiere_id, laize_id, quantite) VALUES (?, ?, 3)", (VELIN, L410))
    c.execute("INSERT INTO mp_emplacements (matiere_id, laize_id, emplacement, quantite) VALUES (?, ?, 'B3', 2)", (VELIN, L410))
    C1, C2 = machine("Machine A"), machine("Machine B")

    d1 = dossier(C1, "OF1", "2026-12-08T06:00:00", 6800, 410, VELIN)
    d2 = dossier(C2, "OF2", "2026-12-09T06:00:00", 1000, 410, VELIN)   # autre machine, après d1
    d3 = dossier(C1, "OF3", "2026-12-10T06:00:00", 3000, 410, VELIN)
    d4 = dossier(C2, "OF4", "2026-12-10T08:00:00", 500, 330, VELIN)    # laize absente du stock
    dossier(C1, "OF0", "2026-12-07T06:00:00", 50000, 410, VELIN, destock="done")  # déjà sorti
    # OF sans laize, fiche technique en 330, planning en 410 : la jauge suit
    # le planning (la laize affichée sur la tuile).
    d5 = dossier(C2, "OF5", "2026-12-11T06:00:00", 100, None, VELIN, lz_planning=410, lz_fiche=330)
    c.commit()

    p = psm.projeter(c)
    lig = {int(k): v["lignes"][0] for k, v in p["dossiers"].items() if v["lignes"]}
    avec = [e for e in p["ordre"] if p["dossiers"][str(e)]["lignes"]]
    check("ordre du planning, toutes machines", avec[:4], [d1, d2, d3, d4])
    # Panneau Matière (07/12/2026) : tous les dossiers à venir sont listés ;
    # un dossier déjà déstocké l'est sans ligne, avec sa raison.
    sorti = [d for d in p["dossiers"].values() if d["reference"] == "OF0"]
    check("dossier déstocké : listé sans matière, raison donnée",
          [(d["lignes"], d["sans_matiere"]) for d in sorti], [([], "déjà déstocké")])
    check("dossier déstocké : hors du calcul", len(avec), 5)
    check("laize du planning prioritaire sur la fiche", lig[d5]["laize_mm"], 410.0)
    check("OF1 : 9 000 − 6 800 = 2 200 m, moins d'une bobine",
          (lig[d1]["avant"], lig[d1]["apres"], lig[d1]["etat"]), (9000.0, 2200.0, "juste"))
    check("OF2 (autre machine) part du reste d'OF1",
          (lig[d2]["avant"], lig[d2]["apres"], lig[d2]["etat"]), (2200.0, 1200.0, "juste"))
    check("OF3 : manque 1 800 m",
          (lig[d3]["apres"], lig[d3]["etat"]), (-1800.0, "manque"))
    check("laize jamais en stock : zéro, donc manque",
          (lig[d4]["avant"], lig[d4]["etat"]), (0.0, "manque"))
    check("emplacements portés par le stock",
          p["stocks"][psm.cle(VELIN, 410)]["emplacements"], [{"emplacement": "B3", "bobines": 2.0}])

    r = psm.rechercher(c, "velin 80", avec_prix=False)
    check("recherche sans accents, plusieurs mots", [m["matiere_id"] for m in r], [VELIN])
    lz = {l["laize_mm"]: l for l in r[0]["laizes"]}
    check("410 : stock, réservé, libre",
          (lz[410.0]["stock_ml"], lz[410.0]["reserve_ml"], lz[410.0]["libre_ml"]), (9000.0, 10900.0, -1900.0))
    check("410 : dossiers qui y puisent", [d["reference"] for d in lz[410.0]["dossiers"]], ["OF1", "OF2", "OF3", "OF5"])
    check("330 : laize réservée sans stock", (lz[330.0]["stock_ml"], lz[330.0]["libre_ml"]), (0.0, -500.0))
    check("recherche sans résultat", psm.rechercher(c, "introuvable"), [])
    check("PP sans besoin ni stock : trouvé, aucune laize", psm.rechercher(c, "pp blanc", avec_prix=False)[0]["laizes"], [])

    # Recherche intelligente (07/12/2026) : un nombre est d'abord une laize.
    r = psm.rechercher(c, "velin 410", avec_prix=False)
    check("« velin 410 » : la seule laize 410", [l["laize_mm"] for l in r[0]["laizes"]], [410.0])
    check("« 410mm » seul : laize, sans texte", [m["matiere_id"] for m in psm.rechercher(c, "410mm", avec_prix=False)], [VELIN])
    check("« laize 330 » : mot vide ignoré", [l["laize_mm"] for l in psm.rechercher(c, "laize 330", avec_prix=False)[0]["laizes"]], [330.0])
    r = psm.rechercher(c, "velin 300", avec_prix=False)
    check("laize absente : la plus proche au-dessus, marquée proche",
          [(l["laize_mm"], l["proche"]) for l in r[0]["laizes"]], [(330.0, True)])
    check("laize trop loin : rien", psm.rechercher(c, "velin 100", avec_prix=False), [])
    check("« vélin 80 » : 80 cherché dans le texte", [m["matiere_id"] for m in psm.rechercher(c, "vélin 80", avec_prix=False)], [VELIN])
    check("faute de frappe d'une lettre", [m["matiere_id"] for m in psm.rechercher(c, "vellin", avec_prix=False)], [VELIN])
    check("catégorie seule : toute la catégorie",
          sorted(m["matiere_id"] for m in psm.rechercher(c, "", avec_prix=False, categorie="frontal")), sorted([VELIN, PP]))
    check("autre catégorie : rien", psm.rechercher(c, "velin", avec_prix=False, categorie="glassine"), [])
    check("catégories présentes", psm.categories_laizees(c), [{"code": "frontal", "libelle": "Frontal"}])

    # ── Achats à venir : miroir RVGI en mémoire ─────────────────────────
    c.execute("INSERT INTO erp_article_matiere (code1, code2, type_code, matiere_id) VALUES ('1091', '0001', 5, ?)", (VELIN,))
    c.commit()
    erp = sqlite3.connect(":memory:")
    erp.row_factory = sqlite3.Row
    erp.executescript("""
        CREATE TABLE cdf_entete (numero INTEGER, rs TEXT, amjc TEXT, corbeille INTEGER);
        CREATE TABLE cdf_ligne (id INTEGER, numero INTEGER, ligne INTEGER, code1 TEXT, code2 TEXT,
                                code3 TEXT, type TEXT, des1 TEXT, qte REAL, amjl TEXT, lpos INTEGER,
                                corbeille INTEGER);
        CREATE TABLE lif_ligne (numero INTEGER, ligne INTEGER, qte REAL, corbeille INTEGER);
        INSERT INTO cdf_entete VALUES (6176, 'Fournisseur A', '2026-10-15 10:00', 0),
                                      (6200, 'Fournisseur B', '2026-11-02 09:00', 0),
                                      (4700, 'Fournisseur C', '2025-04-28 09:00', 0);
        INSERT INTO cdf_ligne VALUES
          (1, 6176, 1, '1091', '0001', '410', '5', 'Velin 80', 12000, '2026-12-04 00:00', 0, 0),
          (2, 6176, 2, '1091', '0001', '330', '5', 'Velin 80', 6000,  '2026-12-21 00:00', 1, 0),
          (3, 6176, 3, '1091', '0001', '330', '5', 'Velin 80', 9000,  '2026-12-21 00:00', 1, 0),
          (4, 6200, 1, '9999', '0001', '500', '7', 'Thermique', 3000, '2026-12-15 00:00', 0, 0),
          (5, 4700, 1, '1091', '0001', '410', '5', 'Velin 80', 8000,  '2025-04-29 00:00', 1, 0),
          (6, 6200, 2, '1091', '0001', '410', '9', 'Adhesif', 500,    '2026-12-15 00:00', 0, 0);
        INSERT INTO lif_ligne VALUES (6176, 2, 2000, 0), (4700, 1, 1000, 0);
    """)
    a = psm.achats_a_venir(c, erp, aujourdhui="2026-12-07")
    par = {(x["numero"], x["ligne"]): x for x in a["lignes"]}
    check("achats : lignes retenues", sorted(par), [(6176, 1), (6176, 2), (6200, 1)])
    check("achats : partielle reçue en partie, reste 4 000 m",
          (par[(6176, 2)]["reste_ml"], par[(6176, 2)]["bobines"]), (4000.0, 1.3))
    check("achats : en retard de 3 jours", par[(6176, 1)]["retard_j"], 3)
    check("achats : apparié par le triplet", par[(6176, 1)]["cle"], psm.cle(VELIN, 410))
    check("achats : article non apparié compté", (par[(6200, 1)]["matiere_id"], a["non_associees"]), (None, 1))
    check("achats : ligne dormante écartée et comptée", a["dormantes"], 1)
    check("achats : triés par livraison", [x["numero"] for x in a["lignes"]], [6176, 6200, 6176])

    # Besoins totaux : une ligne par matière et par laize, détail par machine.
    # Matière inconnue de MyStock : besoin compté à part, pas dans une ligne.
    dossier(C1, "OF6", "2026-12-12T06:00:00", 700, 410, None)
    c.commit()
    bt = psm.besoins_totaux(c, achats=a)
    check("besoins : machines lues dans les dossiers",
          [m["nom"] for m in bt["machines"]], ["Machine A", "Machine B"])
    par = {(l["matiere_id"], l["laize_mm"]): l for l in bt["lignes"]}
    v410 = par[(VELIN, 410.0)]
    check("besoins : 410 additionné toutes machines", v410["besoin"], 10900.0)
    check("besoins : 410 par machine",
          (v410["par_machine"][str(C1)], v410["par_machine"][str(C2)]), (9800.0, 1100.0))
    check("besoins : rayon, solde, état",
          (v410["stock_ml"], v410["bobines"], v410["solde_ml"], v410["etat"]), (9000.0, 3.0, -1900.0, "manque"))
    check("besoins : 4 dossiers sur la 410", len(v410["dossiers"]), 4)
    check("besoins : à recevoir montré, solde inchangé",
          (v410["a_recevoir_ml"], v410["solde_ml"]), (12000.0, -1900.0))
    check("besoins : 330 jamais en stock",
          (par[(VELIN, 330.0)]["stock_ml"], par[(VELIN, 330.0)]["solde_ml"]), (0.0, -500.0))
    check("besoins : manque d'abord", bt["lignes"][0]["etat"], "manque")
    check("besoins : dossier déstocké non compté",
          any(d["reference"] == "OF0" for l in bt["lignes"] for d in l["dossiers"]), False)
    check("besoins : matière non associée regroupée à part",
          [(h["etat"], [d["reference"] for d in h["dossiers"]]) for h in bt["non_calculables"]],
          [("non_associee", ["OF6"])])

    r = psm.rechercher(c, "velin 80", avec_prix=False, achats=a)
    lz = {l["laize_mm"]: l for l in r[0]["laizes"]}
    check("recherche : à recevoir par laize", (lz[410.0]["a_recevoir_ml"], lz[330.0]["a_recevoir_ml"]), (12000.0, 4000.0))
    check("recherche : les achats ne changent pas le stock libre", lz[410.0]["libre_ml"], -1900.0)
    check("miroir absent : rien, sans erreur", psm.achats_a_venir(c)["present"], False)

print()
print("ÉCHECS :", FAIL if FAIL else "aucun")
sys.exit(1 if FAIL else 0)
