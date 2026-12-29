"""
Fiche rentabilité d'un dossier : collecte du réel, de bout en bout.

Le jeu de données reprend les VRAIES lignes du dossier 9932862 (Danone,
148 × 105 thermique, 600 000 ex, Cohésio 1, novembre 2026) : saisies MyProd,
mouvements MyStock avec leurs retours, prix MyStock, facture RVGI 26110036.
Seul le chiffrage du devis est inventé (le classeur n'est pas dans le dépôt) ;
il est cohérent avec le prix au mille facturé, 11,26 €.

Ce que le test garde :
- la valorisation MyStock d'un dossier (bobines × laize × mètres × €/m²,
  adhésif au kilo, mandrins et cartons à la palette, retours déduits) ;
- le prix de vente lu sur la facture RVGI, par numéro de commande et article,
  ramené aux étiquettes produites quand la facture en compte plus (stock) ;
- le dossier « complet » quand il est produit, déstocké et facturé, et
  seulement si rien ne fait douter du résultat : sinon « à vérifier » ;
- la fenêtre « 7 derniers jours ouvrés » lue dans le calendrier du planning ;
- le croisement compteur / MyStock qui SIGNALE l'écart réel de ce dossier
  (29 395 m au compteur, 23 885 m déstockés après relecture) ;
- sans devis fiable (absent, à valider, illisible, au mauvais prix), le réel se
  calcule quand même et rien ne se compare ; sans mesure, un état explicite.

Lancer : python3 tests/test_rentabilite_reel.py
"""

import contextlib
import io
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))
os.chdir(RACINE)

tmp = tempfile.mkdtemp(prefix="mysifa_rent_reel_")
db = os.path.join(tmp, "test.db")
erp = os.path.join(tmp, "erp.db")
os.environ["DB_PATH"] = db
os.environ["ERP_MIRROR_DB"] = erp
import config; config.DB_PATH = db; config.ERP_MIRROR_DB = erp   # noqa: E402,E702
import database                                          # noqa: E402,F401
import app.core.database as dbmod                        # noqa: E402
dbmod.DB_PATH = db
with contextlib.redirect_stdout(io.StringIO()):
    dbmod.init_db()

from database import get_db                              # noqa: E402
from app.services import devis_chiffrage, erp_mirror     # noqa: E402
erp_mirror.ERP_MIRROR_DB = erp
from app.services.rentabilite_reel import (              # noqa: E402
    consommations_mystock, fiche_rentabilite,
)

FAIL = []


def check(nom, cond, detail=""):
    if cond:
        print(f"  ok  {nom}")
    else:
        print(f"  KO  {nom} {detail}")
        FAIL.append(nom)


def proche(a, b, tol=0.01):
    return a is not None and b is not None and abs(a - b) <= tol * max(1.0, abs(b))


# ── Miroir RVGI : la facture du dossier ─────────────────────────────
e = sqlite3.connect(erp)
e.executescript("""
CREATE TABLE vte_entete (numero INTEGER, corbeille INTEGER, amjf TEXT);
CREATE TABLE vte_ligne (numero INTEGER, corbeille INTEGER, livno INTEGER, ligne INTEGER,
                        code1 TEXT, code2 TEXT, des1 TEXT, qte REAL, pun REAL, htn REAL, cuv TEXT);
INSERT INTO vte_entete VALUES (26110036, 0, '2026-11-10 09:00');
INSERT INTO vte_ligne VALUES (26110036, 0, 9932862, 1, '185', '0009',
                              'Etiquette 148 x 105.125 mm.', 600000, 11.26, 6756.0, '11');
-- Une facture à la corbeille ne compte pas.
INSERT INTO vte_entete VALUES (26119999, 1, '2026-11-11 09:00');
INSERT INTO vte_ligne VALUES (26119999, 0, 9932862, 1, '185', '0009', 'x', 1000, 1, 999.0, '11');
""")
e.commit()
e.close()

# ── Base MySifa ──────────────────────────────────────────────────────
SAISIES = [  # id, date, code, libellé, catégorie, qté traitée, compteur début, compteur fin, fin
    (6471, "2026-11-09T09:57:02", "01", "01 - Démarrer un dossier", "personnel", 0, 7461749, None, None),
    (6472, "2026-11-09T10:28:45", "02", "02 - Calage", "calage", 0, None, None, None),
    (6473, "2026-11-09T10:28:56", "67", "67 - Vidange four colle", "nettoyage", 0, None, None, None),
    (6474, "2026-11-09T11:14:21", "03", "03 - Production", "production", 0, None, None, None),
    (6475, "2026-11-09T11:53:43", "62", "62 - Remplissage colle Errépi", "arret", 0, None, None, None),
    (6476, "2026-11-09T12:05:28", "88", "88 - Reprise production", "production", 0, None, None, None),
    (6477, "2026-11-09T12:52:23", "89", "89 - Fin de production", "personnel", 240000, None, 7473396, 0),
    (6480, "2026-11-09T12:55:07", "01", "01 - Démarrer un dossier", "personnel", 0, 7473396, None, None),
    (6481, "2026-11-09T12:56:27", "95", "95 - Problème fondoir", "arret", 0, None, None, None),
    (6488, "2026-11-09T13:39:03", "88", "88 - Reprise production", "production", 0, None, None, None),
    (6491, "2026-11-09T16:54:00", "89", "89 - Fin de production", "personnel", 360000, None, 7491144, 1),
]
MATIERES = [  # id, catégorie, référence, ml/bobine, €/m², unités/palette, prix unitaire
    (31, "frontal", "70gsm TOP Thermal", 12000, 0.140286, None, 0),
    (53, "glassine", "60gsm glassine jaune", 18100, 0.114286, None, 0),
    (24, "adhesif", "2028Y", None, None, 1200, 2.554362),
    (4, "mandrin", "Ø 76 mm", None, None, 338, 1.1495),
    (20, "carton", "385 x 385 x 311 mm", None, None, 260, 0.99),
    (39, "palette", "Europe", None, None, None, 8.5),
]
MOUVEMENTS = [  # matière, laize, type, quantité
    (31, 3, "sortie", 2.449583), (53, 3, "sortie", 1.624033), (24, None, "sortie", 276.313),
    (4, None, "sortie", 0.066203), (20, None, "sortie", 0.384615), (39, None, "sortie", 4.0),
    (31, 3, "entree", 0.459166), (53, 3, "entree", 0.30442), (4, None, "entree", 0.016236),
    (20, None, "entree", 0.096153), (39, None, "entree", 1.0),
]

with get_db() as conn:
    conn.execute("INSERT OR IGNORE INTO machines (id, nom, code, actif) VALUES (1, 'Cohésio 1', 'C1', 1)")
    conn.execute(
        """INSERT INTO planning_entries (id, machine_id, position, reference, client, format_l, format_h,
               statut, numero_of, ref_produit, laize, destockage)
           VALUES (707, 1, 1, '9932862', 'DANONE', 148, 105.125, 'termine', '9932862', '185/0009', 470, 'done')""")
    for (i, d, code, lib, cat, qte, deb, fin, fin_dos) in SAISIES:
        # Deux équipes, comme dans la réalité : `dossier_stats` range les
        # quantités par conducteur et par jour.
        operateur = "Tony Cathelineau" if i < 6480 else "907 - DENIS Alan"
        data = {"operateur": operateur, "date_operation": d, "operation": lib,
                "no_dossier": "9932862", "machine": "Cohésio 1"}
        conn.execute(
            """INSERT INTO production_data (id, operateur, date_operation, operation, operation_code,
                   operation_severity, operation_category, machine, no_dossier, quantite_traitee,
                   metrage_total_debut, metrage_total_fin, metrage_reel, metrage_prevu, fin_dossier,
                   est_annule, planning_entry_id, data)
               VALUES (?,?,?,?,?,'info',?,'Cohésio 1','9932862',?,?,?,?,?,?,0,707,?)""",
            (i, operateur, d, lib, code, cat, qte, deb, fin, fin, deb, fin_dos, json.dumps(data)))
    conn.execute("INSERT OR IGNORE INTO mp_laizes (id, valeur_mm, label, ordre, actif, created_at) "
                 "VALUES (3, 470, '470 mm', 3, 1, '2026-01-01')")
    for (mid, cat, ref, ml, prix_m2, upp, pu) in MATIERES:
        conn.execute(
            """INSERT INTO matieres_premieres (id, categorie, reference, designation,
                   metres_lineaires_par_bobine, prix_eur_m2, unites_par_palette, actif)
               VALUES (?,?,?,?,?,?,?,1)""", (mid, cat, ref, ref, ml, prix_m2, upp))
        conn.execute(
            """INSERT INTO mp_valorisation (matiere_id, prix_unitaire, updated_at, prix_en_usd,
                   taxe_importation, cout_transport_inclus) VALUES (?,?, '2026-11-01', 0, 0, 0)""",
            (mid, pu))
    for (mid, lid, typ, q) in MOUVEMENTS:
        conn.execute(
            """INSERT INTO mp_mouvements (matiere_id, laize_id, type_mouvement, quantite,
                   no_dossier, planning_entry_id, created_at) VALUES (?,?,?,?,'9932862',707,'2026-11-09')""",
            (mid, lid, typ, q))
    # Un mouvement d'un autre dossier ne doit pas entrer dans le compte.
    conn.execute("INSERT INTO mp_mouvements (matiere_id, laize_id, type_mouvement, quantite, no_dossier, "
                 "created_at) VALUES (31, 3, 'sortie', 5, '9932999', '2026-11-09')")
    conn.execute(
        """INSERT INTO devis (id, filename, client, laize, qte_etiquettes, temps_calage_mn,
               temps_calage_impression_mn, temps_production_mn, metrage_production_ml,
               vitesse_theorique, imported_at)
           VALUES (10, '148 x 105 test.xlsx', 'Danone', 470, 600000, 150, 0, 317.5, 22225, 70, '2026-11-06')""")
    conn.execute("INSERT INTO rent_links (planning_entry_id, devis_id, updated_at) VALUES (707, 10, '2026-11-10')")
    # Chiffrage de test, cohérent avec 11,26 € le mille.
    valeurs = {c: None for c in devis_chiffrage.CHAMPS_CHIFFRAGE}
    valeurs.update(prix_m2_corrige=0.30, cout_matiere=23861 * 0.47 * 0.30, cout_encre=0, cout_cliche=0,
                   cout_outil=25.0, cout_emballage=120.0, cout_transport=180.0, cout_production=2805.0,
                   prix_revient=6364.0, remise=0, surmarge=392.0, surmarge_taux=0.0616,
                   prix_vente=6756.0, taux_horaire=360.0, temps_total_mn=467.5, metrage_total_ml=23861.0)
    valeurs["marge_brute"] = 6756.0 - (valeurs["cout_matiere"] + 25 + 120 + 180)
    devis_chiffrage.enregistrer(conn, 10, {"valeurs": valeurs, "sources": {}, "erreurs": []})
    # Un créneau sans devis.
    conn.execute("INSERT INTO planning_entries (id, machine_id, position, reference, statut) "
                 "VALUES (708, 1, 2, '9932999', 'termine')")
    conn.commit()

print("1. Valorisation MyStock du dossier")
with get_db() as conn:
    conso = {c["matiere_id"]: c for c in consommations_mystock(conn, 707, ["9932862"])}
check("frontal : 1,99 bobine nette (retour déduit)", proche(conso[31]["quantite"], 1.990417, 1e-5), conso[31])
check("frontal : 11 226 m² et 1 575 €", proche(conso[31]["surface_m2"], 11226.0, 0.001) and proche(conso[31]["valeur"], 1574.8, 0.001), conso[31])
check("glassine : même surface que le frontal", proche(conso[53]["surface_m2"], conso[31]["surface_m2"], 0.001))
check("adhésif au kilo : 705,8 €", proche(conso[24]["valeur"], 705.8, 0.001), conso[24])
check("mandrins à la palette : 19,4 €", proche(conso[4]["valeur"], 19.41, 0.002), conso[4])
check("cartons à la palette : 74,2 €", proche(conso[20]["valeur"], 74.25, 0.002), conso[20])
check("palettes à l'unité : 3 × 8,5 €", proche(conso[39]["valeur"], 25.5, 1e-6), conso[39])
check("autre dossier exclu", conso[31]["quantite"] < 2.5)

print("2. Fiche du dossier 9932862")
with get_db() as conn:
    f = fiche_rentabilite(conn, 707)
check("compteur et MyStock qui divergent : à vérifier, pas complet",
      f["etat"] == "a_verifier" and not f["manque"] and not f["hors_norme"]
      and any("Compteur et MyStock" in r for r in f["raisons"]), (f["etat"], f.get("raisons")))
from app.services import rentabilite_parametres          # noqa: E402
with get_db() as conn:
    # Tolérance élargie : le même dossier, sans doute, redevient complet.
    rentabilite_parametres.ecrire(conn, "ecart_croisement_pct", 25, "test")
    conn.commit()
    f = fiche_rentabilite(conn, 707)
check("dossier complet : produit, déstocké, facturé, sans doute", f["etat"] == "complet" and not f["manque"]
      and not f["raisons"], (f["etat"], f.get("manque"), f.get("raisons")))
check("racine de commande", f["racine"] == "9932862")
pv = next(p for p in f["parametres"] if p["parametre"] == "Prix de vente")
check("PV = facture RVGI 6 756 € (corbeille exclue)", pv["reel"] == 6756 and pv["source"].startswith("facture RVGI"), pv)
laize = next(p for p in f["parametres"] if p["parametre"] == "Laize")
check("laize réelle 470 mm lue sur les bobines", laize["reel"] == 470 and not laize["modifie"], laize)
met = next(p for p in f["parametres"] if p["parametre"] == "Métrage")
check("métrage compteur 29 395 m", met["reel"] == 29395, met)
check("écart compteur / MyStock dans la fourchette retenue", f["parametres"] and any(
      p["parametre"] == "Surface consommée" and "compteur et MyStock" in p["source"] for p in f["parametres"]), f["parametres"])
emb = next(p for p in f["parametres"] if p["parametre"] == "Emballage")
check("emballage mesuré dans MyStock : 119 €", emb["reel"] == 119 and emb["source"] == "sorties MyStock", emb)
tr = next(p for p in f["parametres"] if p["parametre"] == "Transport")
check("transport sans prix retenu : repris du devis", "non mesuré" in tr["source"], tr)
r = f["reel"]
check("MB en fourchette, bas ≤ probable ≤ haut",
      r["marge_brute"]["bas"] <= r["marge_brute"]["probable"] <= r["marge_brute"]["haut"], r["marge_brute"])
check("coût horaire calculé", r["cout_horaire"] and r["cout_horaire"]["probable"] > 0, r)
check("verdict rendu", f["verdict"]["global"] in ("reussi", "limite", "sous_seuil"), f["verdict"])
cm = f["cascade_marge"]
somme = sum(x["valeur"] for x in cm if x["nature"] != "total")
check("cascade marge : retombe sur la MB réelle", proche(cm[0]["valeur"] + somme, cm[-1]["valeur"], 0.001)
      and proche(cm[-1]["valeur"], r["marge_brute"]["probable"], 0.001), cm)
ce = f["cascade_cout_horaire"]
somme = sum(x["valeur"] for x in ce if x["nature"] != "total")
check("cascade €/h : retombe sur le coût horaire réel", proche(ce[0]["valeur"] + somme, ce[-1]["valeur"], 0.002), ce)
check("pas de re-devisé quand la laize n'a pas changé", f["redevise"] is None)
qte = next(p for p in f["parametres"] if p["parametre"] == "Quantité")
check("quantité produite 600 000 (deux équipes)", qte["reel"] == 600000, qte)
print("     MB", r["marge_brute"], "MB %", r["mb_pct"], "€/h", r["cout_horaire"], "verdict", f["verdict"]["global"])

with get_db() as conn:
    from app.routers.rentabilite import caracteristiques_dossier_devis   # noqa: E402
    ca = caracteristiques_dossier_devis(conn, 707)
    ca_sans = caracteristiques_dossier_devis(conn, 708)
check("caractéristiques : devis lié par défaut, cinq lignes et le prix", ca["devis_id"] == 10 and [l["cle"] for l in ca["lignes"]][5:] == ["prix"], ca)
check("caractéristiques : format du planning faute d'OF, quantité du devis",
      ca["lignes"][0]["dossier"] == "148 × 105.125 mm" and ca["lignes"][1]["devis"] == 600000, ca["lignes"][:2])
check("caractéristiques sans devis : colonne devis vide, aucun écart",
      ca_sans["devis_id"] is None and ca_sans["ecarts"] == 0 and all(l["devis"] is None for l in ca_sans["lignes"]))

with get_db() as conn:
    from app.routers.rentabilite import caracteristiques_devis_seul   # noqa: E402
    cs = caracteristiques_devis_seul(conn, 10)
check("devis seul : ses caractéristiques et son dossier rattaché",
      len(cs["lignes"]) == 6 and cs["lignes"][1]["devis"] == 600000
      and [d["planning_entry_id"] for d in cs["dossiers"]] == [707] and cs["dossiers"][0]["valide"], cs)
try:
    with get_db() as conn:
        caracteristiques_devis_seul(conn, 99999)
    check("devis inconnu : LookupError", False)
except LookupError:
    check("devis inconnu : LookupError", True)

print("2 ter. Vérifier le calcul")
with get_db() as conn:
    f = fiche_rentabilite(conn, 707)
    sec = fiche_rentabilite(conn, 707, relire=False)
ve, r = f["verification"], f["reel"]
V = {l["cle"]: l for l in ve["lignes"]}
check("ordre de la soustraction", [l["cle"] for l in ve["lignes"]] == [
    "prix_vente", "cout_matiere", "cout_encre", "cout_cliche", "cout_outil", "cout_emballage", "cout_transport",
    "marge_brute", "mb_pct", "heures", "cout_horaire"])
postes = [c for c in V if c.startswith("cout_") and c != "cout_horaire"]
for cote in ("devis", "reel"):
    check(f"{cote} : prix − postes = marge", proche(V["prix_vente"][cote] - sum(V[c][cote] or 0 for c in postes),
                                                    V["marge_brute"][cote], 1e-4), V)
check("même marge que la fiche", proche(V["marge_brute"]["reel"], r["marge_brute"]["probable"], 1e-4)
      and proche(V["mb_pct"]["reel"], r["mb_pct"]["probable"], 1e-3), (V["marge_brute"], r["marge_brute"]))
check("même coût horaire que la fiche", proche(V["cout_horaire"]["reel"], r["cout_horaire"]["probable"], 1e-3)
      and proche(V["cout_horaire"]["devis"], f["devis_calcul"]["cout_horaire"], 1e-3), V["cout_horaire"])
check("nature : facture et stock mesurés, outil et transport repris du devis",
      [V[c]["nature"] for c in ("prix_vente", "cout_matiere", "cout_emballage", "cout_outil", "cout_transport")]
      == ["mesure", "mesure", "mesure", "devis", "devis"], V)
check("le détail dit ce qui n'est pas mesuré", any("outil, transport" in n for n in ve["notes"]), ve["notes"])
check("facture en clair", [(x["numero"], x["montant"], x["unite"]) for x in ve["factures"]]
      == [("26110036", 6756.0, "le mille")], ve["factures"])
check("temps du dossier", len(ve["temps"]) == 1 and ve["temps"][0]["qte_etiquettes"] == 600000, ve["temps"])
fr = next(c for c in f["consommations"] if c["matiere_id"] == 31)
check("sortie refaisable à la main", proche(fr["quantite"] * fr["ml_bobine"] * fr["laize_mm"] / 1000 * fr["prix"],
                                           fr["valeur"], 1e-3) and fr["compte_en"] == "matière", fr)
check("tableau de bord : sans le détail", "factures" not in sec["verification"])

print("2 quater. Fichier du devis et montants manquants")
from app.services import rentabilite_reel as rr                      # noqa: E402
from app.services.devis_chiffrage import chemin_fichier, etat_montants  # noqa: E402
config.DEVIS_UPLOAD_DIR = os.path.join(tmp, "devis")
os.makedirs(config.DEVIS_UPLOAD_DIR)
for n in ("a.xlsx", "secret.env"):
    Path(config.DEVIS_UPLOAD_DIR, n).write_bytes(b"x")
Path(tmp, "dehors.xlsx").write_bytes(b"x")
check("fichier conservé retrouvé", chemin_fichier("a.xlsx") is not None)
check("chemin absolu ou remontant : refusé", chemin_fichier(os.path.join(tmp, "dehors.xlsx")) is None
      and chemin_fichier("../dehors.xlsx") is None)
check("extension étrangère aux devis : refusée", chemin_fichier("secret.env") is None and chemin_fichier("") is None)
check("états des montants", [etat_montants(True, 5.0, True), etat_montants(True, None, True),
                             etat_montants(False, None, True), etat_montants(False, None, False)]
      == ["lus", "illisibles", "a_lire", "absent"])
with get_db() as conn:
    conn.executemany("INSERT INTO devis (id, filename, date_devis, fichier_chemin, imported_at) VALUES (?,?,?,?,'2026-12-01')",
                     [(20, "vieux.xlsx", "2026-01-01", "a.xlsx"), (21, "recent.xlsx", "2026-12-01", "a.xlsx"),
                      (22, "perdu.xlsx", "2026-12-02", "perdu.xlsx"), (23, "lie.xlsx", "2026-01-01", "a.xlsx")])
    conn.execute("INSERT INTO rent_links (planning_entry_id, devis_id, updated_at) VALUES (708, 23, '2026-12-01')")
    conn.commit()
    check("à lire : liés d'abord, puis récents ; ni lus ni perdus", rr.montants_a_lire(conn) == [23, 21, 20], rr.montants_a_lire(conn))
rr.RATTRAPAGE_PAUSE_S = 0
check("rattrapage lancé", rr.rattraper_montants([23, 21, 20]))
import time as _t                                                     # noqa: E402
for _ in range(200):
    if not rr._verrou_rattrapage.locked():
        break
    _t.sleep(0.05)
with get_db() as conn:
    check("un classeur illisible n'est pas relu sans fin", rr.montants_a_lire(conn) == [])
    ill = fiche_rentabilite(conn, 708)
    check("et la fiche dit pourquoi", ill["devis_etat"] == "illisible" and "Montants du devis illisibles." in ill["devis_raison"] and not ill["a_lire"], ill)
    conn.execute("DELETE FROM rent_links WHERE planning_entry_id=708")
    for t in ("devis_chiffrage WHERE devis_id", "devis WHERE id"):
        conn.execute(f"DELETE FROM {t} IN (20,21,22,23)")
    conn.commit()

from app.services import rentabilite_lancement as rl     # noqa: E402
print("2 bis. Le calage du devis partagé avec un autre dossier de la commande")
with get_db() as conn:
    avant = fiche_rentabilite(conn, 707)
    conn.execute("""INSERT INTO planning_entries (id, machine_id, position, reference, client, format_l, format_h,
                        statut, numero_of, ref_produit, laize, planned_end)
                    VALUES (909, 1, 9, '9932862 - L2', 'DANONE', 148, 105.125, 'termine', '', '185/0010', 470, '2026-11-10')""")
    for d, code, lib, cat, q, deb, fin in (("2026-11-10T08:00:00", "01", "01 - Démarrer un dossier", "personnel", 0, 100, None),
                                           ("2026-11-10T08:00:10", "03", "03 - Production", "production", 0, None, None),
                                           ("2026-11-10T10:00:00", "89", "89 - Fin de production", "personnel", 200000, None, 8000)):
        conn.execute("""INSERT INTO production_data (operateur, date_operation, operation, operation_code, operation_severity,
                            operation_category, machine, no_dossier, quantite_traitee, metrage_total_debut, metrage_total_fin,
                            fin_dossier, est_annule, data)
                        VALUES ('Tony', ?, ?, ?, 'info', ?, 'Cohésio 1', '9932862 - L2', ?, ?, ?, ?, 0, '{}')""",
                     (d, lib, code, cat, q, deb, fin, int(code == "89")))
    apres = fiche_rentabilite(conn, 707)
    conn.rollback()
la = apres["lancement"]
check("fiche seule : une seule lecture", "reparti" not in avant)
# Un frère qui n'a pas calé : ce dossier-ci a calé pour deux.
moi = {"heures": 4.0, "commande": "c", "reparti": {"heures": 3.0}}
lu = rl.lecture(moi)
check("lecture répartie, mesure gardée", lu["heures"] == 3.0 and rl.mesuree(lu)["heures"] == 4.0
      and rl.lecture(moi, False)["heures"] == 4.0 and rl.lecture({"heures": 1})["heures"] == 1)
check("fiche seule : pas de partage", avant["lancement"] is None)
check("fiche : trois quarts du calage du devis", la and la["part"] == 0.75 and la["part_devis_calage_mn"] == 112.5, la)
h0, h1 = avant["devis_calcul"]["heures"], apres["devis_calcul"]["heures"]
check("heures prévues allégées de la part de l'autre dossier", abs((h0 - h1) * 60 - 37.5) < 0.01, (h0, h1))
check("le réel mesuré ne bouge pas", avant["reel"]["cout_horaire"] == apres["reel"]["cout_horaire"])
check("marge devisée inchangée", abs(avant["devis_calcul"]["marge_brute"] - apres["devis_calcul"]["marge_brute"]) < 0.01)
check("commande : calage entier transmis", apres["agregat"]["calage_devis_mn"] == 150)
ce = apres["cascade_cout_horaire"]
check("cascade €/h : retombe toujours sur le réel",
      proche(ce[0]["valeur"] + sum(x["valeur"] for x in ce if x["nature"] != "total"), ce[-1]["valeur"], 0.002), ce)

print("3. États explicites")
with get_db() as conn:
    vide = fiche_rentabilite(conn, 708)
    check("ni devis ni mesure : rien à calculer", (vide["etat"], vide["devis_etat"]) == ("sans_mesure", "aucun"), vide)

    # ── Le réel sans devis fiable ────────────────────────────────
    ref = fiche_rentabilite(conn, 707)
    CH = devis_chiffrage.CHAMPS_CHIFFRAGE
    for i in range(20):
        conn.execute("INSERT INTO devis (id, filename, imported_at) VALUES (?, 'x.xlsx', '2026-01-01')", (900 + i,))
        devis_chiffrage.enregistrer(conn, 900 + i, {"valeurs": {**{c: None for c in CH}, "prix_vente": 1000.0, "cout_outil": 5.0,
                                    "cout_emballage": 20.0, "cout_transport": 30.0}, "sources": {}, "erreurs": []})

    def sans(sql, *args):
        conn.execute("SAVEPOINT essai")
        conn.execute(sql, args)
        fiche = fiche_rentabilite(conn, 707)
        conn.execute("ROLLBACK TO essai")
        return fiche
    f = sans("DELETE FROM rent_links WHERE planning_entry_id=707")
    V = {l["cle"]: l for l in f["verification"]["lignes"]}
    check("sans devis : complet, jugé sur le réel", (f["etat"], f["devis_etat"]) == ("complet", "aucun") and f["verdict"]["global"], (f["etat"], f["raisons"]))
    check("même prix, même matière, mêmes heures qu'avec le devis",
          V["prix_vente"]["reel"] == 6756 and f["reel"]["cout_matiere"]["probable"] == ref["reel"]["cout_matiere"]["probable"]
          and f["reel"]["heures"] == ref["reel"]["heures"], f["reel"])
    check("poste non mesuré : sa part habituelle du prix", V["cout_transport"]["reel"] == round(6756 * 20 * 30 / 20746, 2)
          or abs(V["cout_transport"]["reel"] - 6756 * (20 * 30 + 180) / (20 * 1000 + 6756)) < 0.01, V["cout_transport"])
    check("… et dit estimé ; l'emballage mesuré le reste", V["cout_transport"]["nature"] == "estime"
          and V["cout_emballage"]["nature"] == "mesure" and V["cout_emballage"]["reel"] == ref["verification"]["lignes"][5]["reel"], V)
    check("rien ne se compare", not f["comparaison"] and not f["parametres"] and not f["cascade_marge"] and not f["devis_calcul"]
          and all(l["devis"] is None for l in f["verification"]["lignes"]) and f["agregat"]["devis_id"] is None, f["verification"])
    check("prix − postes = marge", abs(V["prix_vente"]["reel"] - sum(l["reel"] for c, l in V.items() if c.startswith("cout_") and c != "cout_horaire")
                                      - V["marge_brute"]["reel"]) < 0.02, V["marge_brute"])
    rp = f["repartition"]
    check("mode réel : postes + marge = prix, en euros et en %", abs(sum(l["valeur"] for l in rp["prix"]) - 6756) < 0.05
          and abs(sum(l["pct"] for l in rp["prix"]) - 100) < 0.5 and rp["prix"][-1]["cle"] == "marge", rp["prix"])
    check("mode réel : postes non mesurés signalés", {l["cle"] for l in rp["prix"] if l["estime"]} >= {"cout_transport"}, rp["prix"])
    check("mode réel : les temps font les heures machine", rp["temps"]
          and abs(sum(l["valeur"] for l in rp["temps"]) - f["reel"]["heures"]["probable"]) < 0.03, rp["temps"])
    f = sans("UPDATE rent_links SET origine='auto', valide_at=NULL WHERE planning_entry_id=707")
    check("devis proposé, pas validé : le réel seul", (f["etat"], f["devis_etat"]) == ("complet", "propose"), f["etat"])
    f = sans("UPDATE devis_chiffrage SET prix_vente = prix_vente * 2 WHERE devis_id=10")
    check("devis au mauvais prix : écarté, le dossier reste complet",
          (f["etat"], f["devis_etat"]) == ("complet", "prix") and f["prix_devis"]["alerte"] and not f["raisons"], (f["etat"], f["raisons"]))
    check("… et sa marge ne vient pas de lui", abs(f["reel"]["mb_pct"]["probable"] - ref["reel"]["mb_pct"]["probable"]) < 3, f["reel"]["mb_pct"])
    f = sans("DELETE FROM devis_chiffrage WHERE devis_id=10")
    check("devis sans montants lus : le réel seul", (f["etat"], f["devis_etat"]) == ("complet", "illisible"), f["etat"])
    conn.execute("SAVEPOINT essai")
    conn.execute("DELETE FROM rent_links WHERE planning_entry_id=707")
    conn.execute("DELETE FROM mp_mouvements WHERE planning_entry_id=707")
    f = fiche_rentabilite(conn, 707)
    check("sans devis ni matière déstockée : pas de résultat inventé", f["etat"] == "sans_mesure" and f["manque"] == ["matière déstockée"], f)
    conn.execute("ROLLBACK TO essai")
    conn.rollback()
    conn.execute("DELETE FROM devis_chiffrage WHERE devis_id=10")
    conn.commit()
    from app.services.rentabilite_sans_devis import quantite_douteuse   # noqa: E402
    check("quantité loin de l'OF", quantite_douteuse(1.8, 1800000, 3) and not quantite_douteuse(900000, 1800000, 3) and not quantite_douteuse(5, 0, 3))
    try:
        fiche_rentabilite(conn, 99999)
        check("créneau inconnu : LookupError", False)
    except LookupError:
        check("créneau inconnu : LookupError", True)

print("4. Non facturé : provisoire, PV estimé")
with get_db() as conn:
    devis_chiffrage.enregistrer(conn, 10, {"valeurs": valeurs, "sources": {}, "erreurs": []})
    conn.commit()
e = sqlite3.connect(erp)
e.execute("DELETE FROM vte_ligne")
e.commit()
e.close()
with get_db() as conn:
    f = fiche_rentabilite(conn, 707)
check("provisoire, il manque la facture", f["etat"] == "provisoire" and f["manque"] == ["facture"], f.get("manque"))
pv = next(p for p in f["parametres"] if p["parametre"] == "Prix de vente")
check("PV estimé depuis le devis", pv["source"].startswith("estimé") and pv["reel"] == 6756, pv)

print("4 bis. Production pour le stock : prix facturé de l'article")
e = sqlite3.connect(erp)
e.executescript("""
INSERT INTO vte_entete VALUES (26120001, 0, '2026-11-20 09:00');
INSERT INTO vte_ligne VALUES (26120001, 0, 9939999, 1, '185', '0009', 'x', 100000, 12.0, 1200.0, '11');
INSERT INTO vte_entete VALUES (26050001, 0, '2026-05-20 09:00');
INSERT INTO vte_ligne VALUES (26050001, 0, 9930500, 1, '185', '0009', 'x', 100000, 10.0, 1000.0, '11');
""")
e.commit()
e.close()
from app.services.rentabilite_reel import prix_facture_article  # noqa: E402
px = prix_facture_article("185/0009 - box", "2026-11-09")
check("facture la plus proche de la production", px == {"facture": "26120001", "date": "2026-11-20", "prix_mille": 12.0}, px)
check("article jamais facturé : rien", prix_facture_article("185/0010", "2026-11-09") is None)
check("facture trop ancienne : rien", prix_facture_article("185/0009", "2029-01-01") is None)
with get_db() as conn:
    avant = tuple(conn.execute("SELECT reference, numero_of, planned_end FROM planning_entries WHERE id=707").fetchone())
    conn.execute("INSERT OR IGNORE INTO rent_prod_links (planning_entry_id, no_dossier) VALUES (707, '9932862')")
    conn.execute("UPDATE planning_entries SET reference='Stock 185/0009', numero_of='', planned_end='2026-11-09T16:54:00' WHERE id=707")
    # Les saisies gardent leur numéro dans la réalité : ici on le retire aussi.
    conn.execute("UPDATE production_data SET no_dossier='Stock 185/0009' WHERE no_dossier='9932862'")
    conn.execute("DELETE FROM rent_prod_links WHERE planning_entry_id=707")
    f = fiche_rentabilite(conn, 707)
    pv = next(p for p in f["parametres"] if p["parametre"] == "Prix de vente")
    check("stock : jugé, 600 000 ex à 12 €", pv["reel"] == 7200 and "facture" not in f["manque"], (pv, f["manque"]))
    check("stock : prix estimé signalé", (f["prix_estime"] or {}).get("prix_mille") == 12.0
          and any("production pour le stock" in a["message"] for a in f["alertes"]), f["alertes"])
    conn.execute("UPDATE planning_entries SET reference='M760 + Stock' WHERE id=707")
    conn.execute("UPDATE production_data SET no_dossier='M760 + Stock' WHERE no_dossier='Stock 185/0009'")
    f = fiche_rentabilite(conn, 707)
    check("marché : attend toujours sa facture", f["prix_estime"] is None and "facture" in f["manque"], f["manque"])
    conn.rollback()
    check("jeu de test rétabli", tuple(conn.execute(
        "SELECT reference, numero_of, planned_end FROM planning_entries WHERE id=707").fetchone()) == avant)
e = sqlite3.connect(erp)
e.execute("DELETE FROM vte_ligne")
e.execute("DELETE FROM vte_entete WHERE numero IN (26120001, 26050001)")
e.commit()
e.close()

print("5. Tableau de bord")
from datetime import date                                # noqa: E402
from app.services.rentabilite_reel import bornes_periode, tableau_de_bord  # noqa: E402
check("période 30 jours", bornes_periode("last30", date(2026, 11, 20)) == ("2026-10-22", "2026-11-20"))
check("période année", bornes_periode("thisYear", date(2026, 11, 20)) == ("2026-01-01", "2026-11-20"))
check("période tout", bornes_periode("all") == (None, None))
from app.services.rentabilite_reel import debut_jours_ouvres  # noqa: E402
with get_db() as conn:
    # Vendredi 20/11/2026 : 7 jours ouvrés = du jeudi 12 au vendredi 20.
    check("7 jours ouvrés : week-end sauté", debut_jours_ouvres(conn, 7, date(2026, 11, 20)) == date(2026, 11, 12))
    conn.execute("INSERT INTO planning_holidays (machine_id, date, is_off) SELECT id, '2026-11-16', 1 FROM machines")
    conn.commit()
    # 16/11 off pour toutes les machines, 11/11 férié au calendrier : on remonte au 10.
    check("7 jours ouvrés : jours off de toutes les machines sautés",
          debut_jours_ouvres(conn, 7, date(2026, 11, 20)) == date(2026, 11, 10))
    check("période 7 jours ouvrés par défaut", bornes_periode("ouvres7", date(2026, 11, 20), conn) == ("2026-11-10", "2026-11-20"))
    conn.execute("DELETE FROM planning_holidays WHERE date='2026-11-16'")
    conn.commit()
with get_db() as conn:
    t = tableau_de_bord(conn, "all")
check("dossier non facturé : en attente, hors compteurs",
      t["comptes"]["attente"] == 1 and t["comptes"]["complets"] == 0 and len(t["dossiers"]) == 1, t["comptes"])
e = sqlite3.connect(erp)
e.execute("INSERT INTO vte_ligne VALUES (26110036, 0, 9932862, 1, '185', '0009', 'x', 600000, 11.26, 6756.0, '11')")
e.commit()
e.close()
with get_db() as conn:
    conn.execute("UPDATE planning_entries SET planned_end='2026-11-09T16:54:00' WHERE id=707")
    conn.commit()
    t_cache = tableau_de_bord(conn, "all")
    t = tableau_de_bord(conn, "all", force=True)
    t_machine = tableau_de_bord(conn, "all", "Autre machine")
    t_hors = tableau_de_bord(conn, "last30")  # la date du dossier dépend du jour du test
check("cache : sans « Recalculer », la fiche gardée sert encore", t_cache["comptes"]["attente"] == 1, t_cache["comptes"])
check("dossier facturé : complet et compté", t["comptes"]["complets"] == 1
      and sum(t["comptes"][k] for k in ("reussi", "limite", "sous_seuil")) == 1, t["comptes"])
check("créneau sans devis absent de la liste", all(d["planning_entry_id"] != 708 for d in t["dossiers"]))
check("dossier daté et pondérable", t["dossiers"][0]["date"] == "2026-11-09"
      and t["dossiers"][0]["heures"] > 0 and t["dossiers"][0]["marge_brute"] is not None, t["dossiers"][0])
check("filtre machine", t_machine["dossiers"] == [] and t["machines"] == ["Cohésio 1"])
check("causes en points de marge", t["causes_marge"] and all("valeur" in c for c in t["causes_marge"]), t["causes_marge"])
check("mode réel : totaux et répartition de la période", t["totaux"]["prix_vente"] > 0
      and abs(sum(l["valeur"] for l in t["repartition"]["prix"]) - t["totaux"]["prix_vente"]) < 0.05, t["repartition"])
cmp_ = t["comparaison"]
check("comparaison : prévu et réel retombent chacun sur leur prix", cmp_["commandes"] == t["comptes"]["compares"] == 1
      and abs(sum(l["valeur"] for l in cmp_["devis"]["prix"]) - cmp_["devis_prix_vente"]) < 0.1
      and abs(sum(l["valeur"] for l in cmp_["reel"]["prix"]) - cmp_["prix_vente"]) < 0.1, cmp_)
check("comparaison : les temps prévus font les heures du devis",
      abs(sum(l["valeur"] for l in cmp_["devis"]["temps"]) - cmp_["devis_heures"]) < 0.03, cmp_)
check("écart MB calculé", t["ecart_mb_pts"] is not None and t["cout_horaire_median"] is not None)
d1 = t["dossiers"][0]
check("marge pondérée = MB ÷ PV des complets", t["mb_pct_pondere"] is not None
      and abs(t["mb_pct_pondere"] - d1["marge_brute"] / d1["prix_vente"] * 100) < 0.01, (t["mb_pct_pondere"], d1["marge_brute"], d1["prix_vente"]))
check("devisé pondéré et €/h médian devisé", t["devis_mb_pct_pondere"] is not None and t["devis_cout_horaire_median"] is not None)
with get_db() as conn:
    conn.execute("UPDATE machines SET rent_suivi_devis=0 WHERE id=1")
    conn.commit()
    check("machine retirée du suivi : exclue", tableau_de_bord(conn, "all", force=True)["dossiers"] == [])

print("6. Commandes groupées, devis partagé, résultat hors norme")
from app.services.rentabilite_reel import devis_ramene, racines_commande  # noqa: E402
check("commandes abrégées", racines_commande({"numero_of": "9932574-75-77-78", "reference": ""}, [])
      == ["9932574", "9932575", "9932577", "9932578"])
check("commandes à la barre", racines_commande({"numero_of": "9932729/730/731", "reference": ""}, [])
      == ["9932729", "9932730", "9932731"])
check("date et référence article ignorées", racines_commande({"numero_of": "01/10/2026 - Cdes Ref 961/0008", "reference": ""}, []) == [])
vr = devis_ramene({"prix_vente": 20000.0, "cout_matiere": 10000.0, "metrage_total_ml": 100000.0,
                   "temps_total_mn": 1000.0, "marge_brute": 9000.0}, 0.2, 100)
check("devis ramené au cinquième", vr["prix_vente"] == 4000 and vr["metrage_total_ml"] == 20000, vr)
check("calage non divisé", abs(vr["temps_total_mn"] - (100 + 900 * 0.2)) < 1e-9, vr)
vr = devis_ramene({"temps_total_mn": 1000.0}, 0.2, 100, 0.25)
check("calage partagé entre dossiers d'un lancement", abs(vr["temps_total_mn"] - (25 + 900 * 0.2)) < 1e-9, vr)
vr = devis_ramene({"temps_total_mn": 1000.0}, 1.0, 100, 0.9)
check("calage partagé même à quantité égale", abs(vr["temps_total_mn"] - (90 + 900)) < 1e-9, vr)
e = sqlite3.connect(erp)
e.execute("UPDATE vte_ligne SET htn = 600")    # facture d'une autre commande : 600 € au lieu de 6 756 €
e.commit()
e.close()
with get_db() as conn:
    conn.execute("UPDATE machines SET rent_suivi_devis=1 WHERE id=1")
    conn.commit()
    f = fiche_rentabilite(conn, 707)
    t = tableau_de_bord(conn, "all", force=True)
check("résultat hors norme : à vérifier", f["etat"] == "a_verifier" and f["hors_norme"], (f["etat"], f.get("hors_norme")))
check("hors norme : hors des compteurs", t["comptes"]["complets"] == 0 and t["comptes"]["a_verifier"] == 1, t["comptes"])

print("7. Une commande en plusieurs dossiers")
from app.services.rentabilite_reel import cle_commande, par_commande  # noqa: E402
check("lignes d'une commande : même clé", cle_commande({"racines": ["9932856"], "reference": "9932856 - L2"})
      == cle_commande({"racines": ["9932856"], "reference": "9932856 - L6"}) == "9932856")
check("marché sans numéro : suffixe de ligne retiré",
      cle_commande({"racines": [], "reference": "Marché 776 - L2"}) == cle_commande({"racines": [], "reference": "Marché 776 L1"}))
check("cadences d'un marché : commandes distinctes",
      cle_commande({"racines": [], "reference": "Marché 646 - 1ere cadence"})
      != cle_commande({"racines": [], "reference": "Marché 646 - 2e cadence"}))


def dossier(i, mb, pv, h, date, etat="complet", qte=300000):
    return {"planning_entry_id": i, "commande": "9932856", "date": date, "heures": h,
            "reference": f"9932856 - L{i}", "client": "Perimedias", "machine": "Cohésio 1", "etat": etat,
            "manque": [] if etat == "complet" else ["facture"], "verdict": {}, "modifies": [],
            "mb_pct": {"bas": mb / pv * 100, "probable": mb / pv * 100, "haut": mb / pv * 100},
            "cout_horaire": {"bas": mb / h, "probable": mb / h, "haut": mb / h},
            "marge_brute": mb, "prix_vente": pv,
            "marge_brute_f": {"bas": mb - 50, "probable": mb, "haut": mb + 50},
            "heures_f": {"bas": h * 0.97, "probable": h, "haut": h * 1.03},
            "agregat": {"prix_vente": pv, "qte": qte, "devis_id": 10, "qte_devis": 600000,
                        "calage_devis_mn": 150, "surface_m2": 5000},
            "cascade_marge": [{"cause": "Calage", "nature": "perte", "valeur": -100}],
            "cascade_cout_horaire": [{"cause": "Calage", "nature": "perte", "valeur": -50}],
            "hors_norme": [], "raisons": [], "alertes": 0}


seuils = {"mb_pct": 40, "cout_horaire": 325}
with get_db() as conn:
    # Le premier dossier porte tout le calage : 4 h pour 3 000 €, le second 1 h.
    cs = par_commande(conn, [dossier(1, 1200, 3000, 4.0, "2026-11-19"),
                             dossier(2, 1500, 3000, 1.0, "2026-11-20")], seuils)
c = cs[0]
check("deux dossiers, une commande", len(cs) == 1 and c["nb_dossiers"] == 2 and len(c["membres"]) == 2, cs)
check("marge de la commande = Σ MB ÷ Σ PV", abs(c["mb_pct"]["probable"] - 2700 / 6000 * 100) < 0.01, c["mb_pct"])
check("coût horaire de la commande = Σ MB ÷ Σ heures", abs(c["cout_horaire"]["probable"] - 2700 / 5) < 0.01, c["cout_horaire"])
check("fourchettes additionnées", c["mb_pct"]["bas"] < c["mb_pct"]["probable"] < c["mb_pct"]["haut"], c["mb_pct"])
check("commande datée de son dernier dossier", c["date"] == "2026-11-20")
check("devis ramené une fois à la quantité totale", c["devis_prix_vente"] == 6756.0, c["devis_prix_vente"])
check("verdict jugé sur la commande", c["verdict"].get("global") in ("reussi", "limite", "sous_seuil"), c["verdict"])
with get_db() as conn:
    cs = par_commande(conn, [dossier(1, 1200, 3000, 4.0, "2026-11-19"),
                             dossier(2, 1500, 3000, 1.0, "2026-11-20", etat="provisoire")], seuils)
check("un dossier non facturé : commande provisoire", cs[0]["etat"] == "provisoire" and cs[0]["manque"] == ["facture"], cs[0]["etat"])
check("il ne manque que la facture : dans les graphiques", cs[0]["prix_attendu"] is True, cs[0].get("prix_attendu"))
with get_db() as conn:
    def attendu(**k):
        return par_commande(conn, [{**dossier(1, 1200, 3000, 4.0, "2026-11-19", etat="provisoire"),
                                    "verdict": {"global": "limite"}, **k}], seuils)[0]["prix_attendu"]
    check("un seul dossier sans facture : dans les graphiques", attendu())
    check("matière non déstockée : pas dans les graphiques", not attendu(manque=["matière déstockée", "facture"]))
    check("facture partielle : pas dans les graphiques", not attendu(manque=["solde de la facture"]))
    check("avertissement : pas dans les graphiques", not attendu(raisons=["Compteur et MyStock"]))

    def sur(*ds):
        return par_commande(conn, list(ds), seuils)[0]["resultat_sur"]
    flou = {**dossier(1, 1200, 3000, 4.0, "2026-11-19", etat="a_verifier"), "manque": [], "imprecis": True,
            "raisons": ["Compteur et MyStock"], "verdict": {"global": "sous_seuil"}}
    check("écart de surface, même résultat des deux côtés : sûr", sur(flou))
    check("écart de surface, résultat à cheval : pas sûr", not sur({**flou, "verdict": {"global": "limite"}}))
    check("autre avertissement : pas sûr", not sur({**flou, "imprecis": False}))
    check("facture manquante en plus : pas sûr", not sur({**flou, "manque": ["facture"]}))
    check("commande complète : pas concernée", not sur(dossier(1, 1200, 3000, 4.0, "2026-11-19")))
    autre = dossier(2, 1500, 3000, 1.0, "2026-11-20", etat="a_verifier")
    check("un autre dossier douteux dans la commande : pas sûr", not sur(flou, {**autre, "manque": []}))
    check("complet : prix connu, rien d'estimé", not attendu(etat="complet", manque=[]))

# ── Commande dont un dossier n'a pas de devis, ou rien de mesurable ──
from app.services.rentabilite_reel import lancements  # noqa: E402


def hors(ref, date, cle="9932856"):
    return {"planning_entry_id": 99, "commande": cle, "reference": ref, "date": date, "etat": "sans_mesure",
            "devis_etat": "aucun", "manque": ["matière déstockée"]}


deux = lambda e: [dossier(1, 1200, 3000, 4.0, "2026-11-19"), {**dossier(2, 1500, 3000, 1.0, "2026-11-20"), "devis_etat": e}]  # noqa: E731
with get_db() as conn:
    mixte = par_commande(conn, deux("propose"), seuils)[0]
    trou = par_commande(conn, [dossier(1, 1200, 3000, 4.0, "2026-11-19"), hors("9932856 - L2", "2026-11-20")], seuils)[0]
    rien = par_commande(conn, [hors("9932856 - L2", "2026-11-20")], seuils)
check("un dossier sans devis fiable : commande complète, sans comparaison", mixte["etat"] == "complet" and mixte["devis_etat"] == "propose"
      and mixte["devis_mb_pct"] is None and not mixte["cascade_marge"] and abs(mixte["mb_pct"]["probable"] - 45) < 0.01, mixte)
check("un dossier impossible à mesurer : provisoire, et dit", trou["etat"] == "provisoire"
      and [m["reference"] for m in trou["hors_calcul"]] == ["9932856 - L2"] and "9932856 - L2" in trou["manque"][0], trou)
check("rien de mesurable : pas de ligne", rien == [])
from app.services import rentabilite_repartition as rep  # noqa: E402
un = {"couts": {c: 10.0 for c, _ in rep.POSTES}, "estimes": ["cout_encre"], "temps": {"calage": 1.0, "production": 2.0, "arrets": 0.5}}
deux_l = rep.somme([un, un, None])
check("commande : postes et temps additionnés", deux_l["couts"]["cout_matiere"] == 20.0 and deux_l["temps"]["production"] == 4.0
      and deux_l["estimes"] == ["cout_encre"], deux_l)
prevu = rep.du_devis({"cout_matiere": 100, "temps_total_mn": 90}, 120)
check("devis : le calage ne dépasse pas le temps prévu", prevu["temps"] == {"calage": 1.5, "production": 0.0, "arrets": 0.0}
      and prevu["couts"]["cout_matiere"] == 100 and prevu["couts"]["cout_encre"] == 0, prevu)
check("devis sans temps : rien à comparer en temps", rep.du_devis({"cout_matiere": 100}, 10)["temps"] == {})
check("un temps manquant ne se devine pas", rep.somme([un, {**un, "temps": {}}])["temps"] == {})
check("sans prix ni mesure : rien à dessiner", rep.lignes(un, 0, 0) == {"prix": [], "temps": []} and rep.somme([]) is None
      and rep.du_dossier({"etat": "sans_mesure"}) is None)
check("même nom un an plus tôt : autre lancement", [len(g) for g in lancements("stock 1153/0027", [
    {"date": "2026-12-23"}, {"date": "2025-11-20"}, {"date": "2026-12-10"}])] == [1, 2])
check("un numéro de commande reste un seul lancement", len(lancements("9932856", [{"date": "2025-11-20"}, {"date": "2026-12-10"}])) == 1)

# ── Facturé plus que produit : le surplus vient du stock ─────────────
# 9932659 (Kiabi) : 476 000 ex produits, facture 26110065 de 1 200 000 ex à
# 10,86 €/mille = 13 032 €. La fiche doit garder 476 000 ex, soit 5 169 €.
from app.services.rentabilite_reel import pv_au_produit  # noqa: E402
pv, fact = pv_au_produit(13032.0, 1200000, 1.0, 476000)
check("facture > produit : ramenée aux étiquettes produites", proche(pv, 5169.36) and fact == 1200000, (pv, fact))
pv, fact = pv_au_produit(6756.0, 600000, 1.0, 600000)
check("facture = produit : inchangée", proche(pv, 6756.0) and fact is None, (pv, fact))
pv, fact = pv_au_produit(6756.0, 500000, 1.0, 600000)
check("facture < produit (surproduction) : inchangée", proche(pv, 6756.0) and fact is None, (pv, fact))
pv, fact = pv_au_produit(10000.0, 1000000, 0.4, 300000)
check("commande à plusieurs créneaux : part puis plafond", proche(pv, 3000.0) and proche(fact, 400000), (pv, fact))
pv, fact = pv_au_produit(10000.0, None, 1.0, 300000)
check("facture sans quantité au mille : inchangée", proche(pv, 10000.0) and fact is None, (pv, fact))

print("10. Un même lancement sous plusieurs noms")


def m(ref, date="2026-12-21", fmt="75 × 80 mm", dev=817):
    return {"reference": ref, "date": date, "format": fmt, "devis_id": dev}


L1, L2 = m("Marché 792+AR 9933126"), m("Marché 792 - L2")
check("même marché, noms différents : réunis", rl.meme_marche(L1, L2))
check("devis pas encore rattaché : réunis", rl.meme_marche({**L1, "devis_id": None}, L2))
check("deux devis différents : séparés", not rl.meme_marche(m("Marché 792", dev=1), L2))
check("une commande, neuf mois d'écart : deux calages", rl.separes(m("a", "2025-05-06"), m("b", "2026-01-30"))
      and not rl.separes(m("a", "2026-12-01"), m("b", "2026-12-21")) and not rl.separes(m("a", ""), m("b")))
check("autre format : séparés", not rl.meme_marche(m("Marché 792/2 box", fmt="105 × 148 mm"), L2))
check("format inconnu : séparés", not rl.meme_marche(m("Marché 792", fmt=""), m("Marché 792 - L2", fmt="")))
check("un mois plus tard : séparés", not rl.meme_marche(m("Marché 792", "2026-11-20"), L2))
check("deux cadences : séparées", not rl.meme_marche(m("Marché 793 - 2ème cadence"), m("Marché 793 - 3ème cadence")))
check("« 4e », « 1ere », « 2ème » cadence, « Prod 1 » reconnus", [rl.cadence(x) for x in (
      "M.718/3 box - 4e cadence", "Marché 646 - 1ere cadence", "Marché 793 - 2ème cadence", "Marché 770  - Prod 1+ 9932662",
      "Marché 792 - L2")] == ["4", "1", "2", "1", None])
check("solde et 4e cadence : séparés", not rl.meme_marche(m("Solde marché 718-1+M787"), m("M718/3 carton - 4e cadence")))
g = rl.reunir([("marché 792", [L2]), ("9932862", [m("9932862")]), ("9933126", [L1])])
check("la commande garde son numéro RVGI", dict((c, len(x)) for c, x in g) == {"9932862": 1, "9933126": 2}, g)
p = rl.partager({"qte": 603000, "calage_mn": 0}, [{"id": 1, "reference": "L1", "qte": 1010000, "calage_mn": 55.4}], 150)
check("L2 : 56 min du devis, 21 min du réel", round(p["part_devis_calage_mn"]) == 56 and round(p["part_calage_mn"]) == 21
      and p["signale"] == "profite" and p["porteur"] == "L1", p)
p = rl.partager({"qte": 1010000, "calage_mn": 55.4}, [{"id": 2, "reference": "L2", "qte": 603000, "calage_mn": 0}], 150)
check("L1 : porte le calage", p["signale"] == "porte" and round(p["part_devis_calage_mn"]) == 94, p)
check("L1 : seul à caler", p["seul_porteur"])
p = rl.partager({"qte": 196800, "calage_mn": 69}, [{"id": 1, "reference": "Reliquat", "qte": 819200, "calage_mn": 158}], 240)
check("calage réparti sur deux dossiers : aucun ne l'a porté seul", p["signale"] == "porte" and not p["seul_porteur"], p)
check("dossier seul, ou frère pas encore produit : rien à partager", rl.partager({"qte": 1, "calage_mn": 9}, []) is None
      and rl.partager({"qte": 1, "calage_mn": 9}, [{"id": 1, "reference": "x", "qte": 0, "calage_mn": 0}]) is None)
import shutil                                            # noqa: E402
shutil.rmtree(tmp, ignore_errors=True)
print()
if FAIL:
    print(f"{len(FAIL)} échec(s) : {FAIL}")
    sys.exit(1)
print("Tous les tests passent.")
