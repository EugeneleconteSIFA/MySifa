"""
ADV : le carnet et sa chaîne de valeur (app/services/adv_commandes.py).

Ce que ce test protège :

1. **Le même carnet que l'ERP.** Ni frais de port (ligne sans référence), ni
   ligne soldée, ni ligne orpheline de son entête.
2. **Le stock est celui de MyStock, et il est partagé.** Deux lignes du même
   article ne revendiquent pas les mêmes étiquettes : la plus urgente est
   servie d'abord, les lots partent en FIFO — sauf une prépa déjà engagée,
   dont les étiquettes sont mises de côté.
3. **Un dossier se rattache par son numéro ET son article** (ou sa ligne
   « - L<n> ») ; un rattachement explicite fait foi.
4. **La fin de prod réelle** (saisie 89) l'emporte sur la fin planifiée.
5. **Un forçage ADV** remplace la valeur affichée sans effacer le calcul.
6. **L'onglet Prépa** range chaque ligne dans le bon groupe.

Bases temporaires : aucune base réelle n'est lue.
"""
import os
import sqlite3
import sys
import tempfile
from datetime import date, timedelta

sys.path.insert(0, ".")
# Aucune base réelle : même si un import tirait la base applicative, il
# tomberait sur un fichier temporaire.
_tmp = tempfile.mkdtemp()
os.environ["DB_PATH"] = os.path.join(_tmp, "jamais.db")
os.environ["ERP_MIRROR_DB"] = os.path.join(_tmp, "jamais_erp.db")
from app.services import erp_mirror as miroir    # noqa: E402
from app.services import adv_commandes as adv    # noqa: E402

ko = 0


def check(libelle, obtenu, attendu):
    global ko
    ok = obtenu == attendu
    if not ok:
        ko += 1
    print(f"  {'OK ' if ok else 'KO '} {libelle}")
    if not ok:
        print(f"       attendu : {attendu!r}\n       obtenu  : {obtenu!r}")


AUJ = adv.aujourdhui_paris()


def jour(n, heure="00:00:00"):
    return (AUJ + timedelta(days=n)).isoformat() + " " + heure


dossier = tempfile.mkdtemp()

# ── Miroir RVGI ──────────────────────────────────────────────────────────────
m = sqlite3.connect(os.path.join(dossier, "miroir.db"))
m.executescript("""
CREATE TABLE cde_entete(id INTEGER PRIMARY KEY, numero INTEGER, rs TEXT, vref TEXT, amjc TEXT);
CREATE TABLE cde_ligne(id INTEGER PRIMARY KEY, numero INTEGER, ligne INTEGER, lpos INTEGER,
    qte REAL, qtep REAL, amje TEXT, amjl TEXT, orig INTEGER, code1 TEXT, code2 TEXT,
    des1 TEXT, vref TEXT);
CREATE TABLE vte_ligne(id INTEGER PRIMARY KEY, code1 TEXT, code2 TEXT);
CREATE TABLE liv_entete(id INTEGER PRIMARY KEY, numero INTEGER);
CREATE TABLE liv_ligne(id INTEGER PRIMARY KEY, numero INTEGER, numcde INTEGER, lignecde INTEGER, qte REAL);
""")
m.executemany("INSERT INTO cde_entete(numero, rs, vref, amjc) VALUES (?,?,?,?)", [
    (9930001, "CLIENT A", "PO-1", jour(-20)),
    (9930002, "CLIENT B", None, jour(-10)),
    (9930003, "CLIENT C", None, jour(-5)),
])
m.executemany("""INSERT INTO cde_ligne(numero, ligne, lpos, qte, qtep, amje, amjl, orig, code1, code2, des1)
                 VALUES (?,?,?,?,?,?,?,?,?,?,?)""", [
    (9930001, 1, 0, 1000, 1000, jour(-2), jour(0), 1, "100", "0001", "Etiquette A"),
    (9930001, 2, 0, 1, 1, jour(-2), jour(0), 1, "", "0", "Frais de port"),
    (9930002, 1, 0, 500, 9999, jour(3), jour(4), 1, "100", "0001", "Etiquette A bis"),
    (9930002, 2, 0, 300, 300, jour(5), jour(6), 1, "300", "0003", "Etiquette D"),
    (9930003, 1, 0, 50, 50, jour(4), jour(5), 2, "200", "0002", "Etiquette stock"),
    (9930003, 2, 2, 10, 10, jour(4), jour(5), 1, "200", "0002", "Soldée"),
    (9939999, 1, 0, 10, 10, jour(1), jour(2), 1, "100", "0001", "Orpheline"),
])
m.execute("INSERT INTO vte_ligne(code1, code2) VALUES ('200', '0002')")
m.execute("INSERT INTO liv_entete(numero) VALUES (500)")
# Un BL de 100 sur B, et un BL orphelin (entête à la corbeille) qui ne compte pas.
m.executemany("INSERT INTO liv_ligne(numero, numcde, lignecde, qte) VALUES (?,?,?,?)",
              [(500, 9930002, 1, 100), (501, 9930002, 1, 50), (500, 9930002, 2, 7)])
m.commit()
m.close()

# ── Base MySifa ──────────────────────────────────────────────────────────────
b = sqlite3.connect(os.path.join(dossier, "mysifa.db"))
b.executescript("""
CREATE TABLE machines(id INTEGER PRIMARY KEY, nom TEXT);
CREATE TABLE produits(id INTEGER PRIMARY KEY, reference TEXT, designation TEXT, unite TEXT);
CREATE TABLE lots_stock(id INTEGER PRIMARY KEY, produit_id INTEGER, emplacement TEXT,
    quantite_restante REAL, date_entree TEXT);
CREATE TABLE bat_entries(id INTEGER PRIMARY KEY, numero_article TEXT, statut TEXT,
    description TEXT, updated_at TEXT);
CREATE TABLE planning_entries(id INTEGER PRIMARY KEY, reference TEXT, numero_of TEXT,
    ref_produit TEXT, statut TEXT, statut_reel TEXT, planned_start TEXT, planned_end TEXT,
    machine_id INTEGER, client TEXT, of_import_id INTEGER);
CREATE TABLE production_data(id INTEGER PRIMARY KEY, planning_entry_id INTEGER,
    operation_code TEXT, date_operation TEXT, est_annule INTEGER);
CREATE TABLE rvgi_rattachements(id INTEGER PRIMARY KEY, piece TEXT, objet TEXT,
    objet_id INTEGER, numero TEXT, ligne INTEGER);
CREATE TABLE expe_departs(id INTEGER PRIMARY KEY, date_enlevement TEXT, date_livraison TEXT,
    transporteur TEXT, statut TEXT, arc TEXT, ref_sifa TEXT, no_bl TEXT,
    planning_entry_id INTEGER, parti_le TEXT);
CREATE TABLE expe_depart_dossiers(id INTEGER PRIMARY KEY, depart_id INTEGER, planning_entry_id INTEGER);
""")
import importlib.util  # noqa: E402  (la vraie migration crée les tables ADV)
spec = importlib.util.spec_from_file_location(
    "mig_adv", "app/core/migrations/2026_11_20_adv_suivi_commandes.py")
mig = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mig)
mig.appliquer(b)
mig.appliquer(b)                      # rejouable
b.executescript(f"""
INSERT INTO machines(id, nom) VALUES (1, 'Machine 1');
INSERT INTO produits(id, reference, designation, unite) VALUES
    (1, '100/0001', 'Etiquette A', 'étiquette'),
    (2, '100/0001 - BOX', 'Etiquette A en box', 'carton'),
    (3, '300/0003', 'Etiquette D', 'étiquette');
INSERT INTO lots_stock(id, produit_id, emplacement, quantite_restante, date_entree) VALUES
    (1, 1, 'E2', 600, '{jour(-1)}'),
    (2, 1, 'E1', 600, '{jour(-30)}'),
    (3, 2, 'BOX', 99, '{jour(-40)}'),
    (4, 3, 'D1', 0, '{jour(-40)}');
INSERT INTO bat_entries(id, numero_article, statut, updated_at) VALUES
    (1, '100/1', 'valide', '{jour(-50)}'),
    (2, '300/0003', 'en_attente', '{jour(-1)}');
INSERT INTO planning_entries(id, reference, numero_of, ref_produit, statut, statut_reel,
    planned_start, planned_end, machine_id) VALUES
    (10, '9930001 - L1', '9930001 - L1', '100/0001', 'termine', NULL, '{jour(-4)}', '{jour(-3, "10:00:00")}', 1),
    (11, '9930002 - L2', '9930002 - L2', '', 'attente', NULL, '{jour(4)}', '{jour(4, "18:00:00")}', 1),
    (12, '9930002 - L7', '9930002 - L7', '', 'attente', NULL, '{jour(2)}', '{jour(2)}', 1),
    (13, 'Autre', 'Autre', '100/0001', 'en_cours', 'reellement_en_saisie', '{jour(0)}', '{jour(1)}', 1);
INSERT INTO production_data(planning_entry_id, operation_code, date_operation, est_annule) VALUES
    (10, '89', '{jour(-3)[:10]}T14:30:00', 0),
    (10, '89', '{jour(-1)[:10]}T09:00:00', 1);
INSERT INTO rvgi_rattachements(piece, objet, objet_id, numero, ligne) VALUES
    ('commande', 'dossier', 13, '9930002', 1);
INSERT INTO expe_departs(id, date_enlevement, transporteur, statut, arc) VALUES
    (100, '{jour(1)[:10]}', 'TRANSP', 'valide', 'Cde 9930001'),
    (101, '{jour(6)[:10]}', 'TRANSP', 'en_attente', NULL),
    (102, '{jour(-20)[:10]}', 'TRANSP', 'valide', 'Envoi précédent 9930003');
INSERT INTO expe_depart_dossiers(depart_id, planning_entry_id) VALUES (101, 11);
INSERT INTO adv_forcages(numero, ligne, etape, valeur, note, maj_le, maj_par) VALUES
    ('9930003', 1, 'bat', 'non', 'Nouveau visuel', '{jour(0)}', 'ADV');
""")
b.commit()
b.close()

miroir.ERP_MIRROR_DB = os.path.join(dossier, "miroir.db")
miroir.DB_PATH = os.path.join(dossier, "mysifa.db")

# ── 1. Le carnet ─────────────────────────────────────────────────────────────
d = adv.construire()
par = {l["cle"]: l for l in d["lignes"]}
print("\nCarnet")
check("frais de port, soldée et orpheline écartés", sorted(par),
      ["9930001-1", "9930002-1", "9930002-2", "9930003-1"])
check("compteur carnet", (d["compteurs"]["carnet"]["lignes"], d["compteurs"]["carnet"]["commandes"]), (4, 3))
check("retard", d["compteurs"]["retard"]["lignes"], 1)
check("tri par expédition", [l["cle"] for l in d["lignes"]],
      ["9930001-1", "9930002-1", "9930003-1", "9930002-2"])

A, B, C, D = par["9930001-1"], par["9930002-1"], par["9930003-1"], par["9930002-2"]

print("\nStock MyStock partagé, FIFO")
check("A servie d'abord, lots FIFO", [(e["emplacement"], e["quantite"]) for e in A["stock"]["emplacements"]],
      [("E1", 600.0), ("E2", 400.0)])
check("A : stock oui", A["etapes"]["stock"]["valeur"], "oui")
check("B : reste = qte − BL vivants, pas qtep", (B["reste"], B["besoin_rvgi"]), (400.0, 9999.0))
check("B : 200 en stock sur 400", (B["stock"]["alloue"], B["etapes"]["stock"]["valeur"]), (200.0, "en_cours"))
check("B : jauge du stock à 50 %, unité accordée", (B["etapes"]["stock"]["jauge"], B["etapes"]["stock"]["detail"]),
      (0.5, "Stock partiel : 200 étiquettes sur 400 (50 %)"))
check("le lot en carton ne sert pas une ligne en étiquettes", A["stock"]["total"], 1200.0)
check("C : rien en stock", C["etapes"]["stock"]["valeur"], "non")
check("à fabriquer = reste à livrer − stock attribué", (A["a_fabriquer"], B["a_fabriquer"], C["a_fabriquer"]),
      (0.0, 200.0, 50.0))

print("\nBAT")
check("BAT validé (référence « 100/1 » normalisée)", A["etapes"]["bat"]["valeur"], "oui")
check("BAT en attente", D["etapes"]["bat"]["valeur"], "en_cours")
check("forçage ADV affiché", (C["etapes"]["bat"]["valeur"], C["etapes"]["bat"]["force"]), ("non", True))
check("calcul conservé sous le forçage", C["etapes"]["bat"]["calcul"], "sans_objet")

print("\nProd et fin de prod")
check("A : dossier par numéro + article", [x["id"] for x in A["dossiers"]], [10])
check("A : prod terminée", A["etapes"]["prod"]["valeur"], "oui")
check("A : fin réelle (saisie 89 non annulée)", (A["fin_prod"][:10], A["fin_prod_reelle"]), (jour(-3)[:10], True))
check("B : le rattachement explicite fait foi", [x["id"] for x in B["dossiers"]], [13])
check("B : en production", B["etapes"]["prod"]["valeur"], "en_cours")
check("D : dossier par « - L2 », pas « - L7 »", [x["id"] for x in D["dossiers"]], [11])
check("D : fin planifiée", (D["fin_prod"][:10], D["fin_prod_reelle"]), (jour(4)[:10], False))
check("C : ligne sur stock, pas de prod", C["etapes"]["prod"]["valeur"], "sans_objet")

print("\nDépart")
check("A : départ par l'ARC", (A["etapes"]["depart"]["valeur"], [x["id"] for x in A["departs"]]), ("oui", [100]))
check("D : départ du dossier, à valider", (D["etapes"]["depart"]["valeur"], [x["id"] for x in D["departs"]]), ("en_cours", [101]))
check("C : un départ passé ne « prévoit » rien", (C["etapes"]["depart"]["valeur"], [x["id"] for x in C["departs"]]),
      ("non", [102]))
check("C : le détail cite le dernier départ", C["etapes"]["depart"]["detail"].startswith("Aucun départ à venir"), True)
check("étape bloquante de A : la prépa", A["bloquante"], "prepa")

# ── 2. Une prépa engagée garde ses étiquettes ────────────────────────────────
b = sqlite3.connect(miroir.DB_PATH)
b.execute("INSERT INTO adv_prepas(numero, ligne, statut, maj_le, maj_par) VALUES ('9930002', 1, 'en_cours', ?, 'LOG')",
          (jour(0),))
b.commit()
b.close()
d = adv.construire()
par = {l["cle"]: l for l in d["lignes"]}
print("\nPrépa engagée")
check("B engagée : servie en premier", (par["9930002-1"]["stock"]["alloue"], par["9930001-1"]["stock"]["alloue"]),
      (400.0, 800.0))
check("B : prépa en cours", par["9930002-1"]["etapes"]["prepa"]["valeur"], "en_cours")

# ── 3. L'onglet Prépa ────────────────────────────────────────────────────────
p = adv.prepa(horizon=4)
groupes = {l["cle"]: l["groupe"] for l in p["lignes"]}
print("\nOnglet Prépa")
check("groupes", groupes, {"9930001-1": "partiel", "9930002-1": "en_cours", "9930003-1": "attente"})
check("horizon : la ligne à J+5 hors champ", "9930002-2" in groupes, False)
check("compte par groupe", {g["cle"]: g["lignes"] for g in p["groupes"]},
      {"preparable": 0, "en_cours": 1, "partiel": 1, "attente": 1, "pretes": 0})

# ── 3 bis. Ordre fixé à la main par l'ADV ────────────────────────────────────
spec_o = importlib.util.spec_from_file_location(
    "mig_ordre", "app/core/migrations/2026_11_24_adv_prepa_priorites.py")
mig_o = importlib.util.module_from_spec(spec_o)
spec_o.loader.exec_module(mig_o)
b = sqlite3.connect(miroir.DB_PATH)
mig_o.appliquer(b)
mig_o.appliquer(b)                    # rejouable
# B n'est plus engagée, mais l'ADV la place en tête ; D (J+5, hors horizon)
# est placée juste après.
b.execute("DELETE FROM adv_prepas WHERE numero='9930002' AND ligne=1")
b.executemany("INSERT INTO adv_prepa_priorites(numero, ligne, rang, maj_le, maj_par) VALUES (?,?,?,?,?)",
              [("9930002", 1, 1, jour(0), "ADV"), ("9930002", 2, 2, jour(0), "ADV")])
b.commit()
b.close()
d = adv.construire()
par = {l["cle"]: l for l in d["lignes"]}
print("\nOrdre fixé à la main")
check("le rang voyage avec la ligne", (par["9930002-1"]["priorite_manuelle"], par["9930001-1"]["priorite_manuelle"]), (1, None))
check("le stock va d'abord à la ligne placée en tête",
      (par["9930002-1"]["stock"]["alloue"], par["9930001-1"]["stock"]["alloue"]), (400.0, 800.0))
p = adv.prepa(horizon=4)
ordre = [l["cle"] for l in p["lignes"]]
check("une ligne placée à la main reste visible hors horizon", "9930002-2" in ordre, True)
check("les lignes placées passent avant l'ordre par date", ordre[:2], ["9930002-1", "9930002-2"])
check("l'ordre manuel est signalé", p["ordre_manuel"], True)

# ── 3 ter. Repiquage ─────────────────────────────────────────────────────────
from app.services import machines_type as mtype  # noqa: E402


def _migrer(fichier):
    sp = importlib.util.spec_from_file_location("mig_" + fichier, "app/core/migrations/" + fichier)
    mod = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(mod)
    bb = sqlite3.connect(miroir.DB_PATH)
    mod.appliquer(bb)
    mod.appliquer(bb)                 # rejouable
    bb.close()


b = sqlite3.connect(miroir.DB_PATH)
print("\nType de machine")
check("avant migration : ancienne règle de nom", mtype.sql_nom_repiquage(b, "machine").startswith("(lower(trim("), True)
b.execute("INSERT INTO machines(id, nom) VALUES (2, 'Repiquage')")
b.commit()
b.close()
for f in ("2026_11_24_machines_type.py", "2026_11_24_planning_repiquage.py", "2026_11_24_adv_repiquage.py"):
    _migrer(f)
b = sqlite3.connect(miroir.DB_PATH)
b.row_factory = sqlite3.Row
check("la migration type les postes de repiquage", [r["type"] for r in b.execute("SELECT type FROM machines ORDER BY id")],
      ["impression", "repiquage"])
check("le type décide, plus le nom", (mtype.est_repiquage_nom(b, "Repiquage"), mtype.est_repiquage_nom(b, "Machine 1")), (True, False))
b.execute("UPDATE machines SET nom='Atelier surimpression' WHERE id=2")
check("un poste renommé reste un poste de repiquage", mtype.est_repiquage_nom(b, "Atelier surimpression"), True)
check("fragment SQL sur les noms typés", mtype.sql_nom_repiquage(b, "machine"), "lower(trim(COALESCE(machine,''))) IN ('atelier surimpression')")
# D (9930002-2) : son dossier 11 est imprimé, coché « pour repiquage » ; un
# dossier de repiquage, sous une autre référence, le désigne comme origine.
b.execute("UPDATE planning_entries SET pour_repiquage=1, statut='termine' WHERE id=11")
b.execute("""INSERT INTO planning_entries(id, reference, numero_of, ref_produit, statut, machine_id, repiquage_source_id, planned_end)
             VALUES (20, 'REP-ATELIER', 'REP-ATELIER', '', 'en_cours', 2, 11, ?)""", (jour(6),))
b.commit()
b.close()
d = adv.construire()
D = {l["cle"]: l for l in d["lignes"]}["9930002-2"]
print("\nRepiquage dans Prod")
check("le repiquage relié rejoint la ligne", sorted(x["id"] for x in D["dossiers"]), [11, 20])
check("repiquage requis, en cours (planning)", (D["repiquage"]["requis"], D["repiquage"]["statut"], D["repiquage"]["manuel"]),
      (True, "en_cours", False))
check("Prod : impression faite, repiquage en cours", (D["etapes"]["prod"]["valeur"], D["etapes"]["prod"]["detail"]),
      ("en_cours", "Impression terminée · repiquage en cours"))
check("la fin de prod tient compte du repiquage", D["fin_prod"][:10], jour(6)[:10])
b = sqlite3.connect(miroir.DB_PATH)
b.execute("INSERT INTO adv_repiquages(numero, ligne, statut, maj_le, maj_par) VALUES ('9930002', 2, 'termine', ?, 'ADV')", (jour(0),))
b.commit()
b.close()
D = {l["cle"]: l for l in adv.construire()["lignes"]}["9930002-2"]
check("statut fixé par l'ADV : Prod faite", (D["etapes"]["prod"]["valeur"], D["repiquage"]["manuel"], D["repiquage"]["calcul"]),
      ("oui", True, "en_cours"))

# ── 4. Miroir absent ─────────────────────────────────────────────────────────
miroir.ERP_MIRROR_DB = os.path.join(dossier, "absent.db")
d = adv.construire()
print("\nMiroir absent")
check("présent = False, aucune ligne", (d["present"], d["lignes"]), (False, []))

# ── 5. Règles de mise en forme ───────────────────────────────────────────────
from app.services import adv_mise_en_forme as mef  # noqa: E402
print("\nMise en forme : validation")
ok_regles = mef.valider([
    {"colonne": "a_fabriquer", "operateur": "gt", "cible": "valeur", "valeur": "0", "ton": "warn"},
    {"colonne": "fin_prod", "operateur": "gt", "cible": "colonne", "valeur": "expedition", "ton": "danger"},
    {"colonne": "expedition", "operateur": "lt", "cible": "aujourdhui", "valeur": "", "ton": "danger"},
    {"colonne": "etape_bat", "operateur": "eq", "cible": "valeur", "valeur": "non", "ton": "danger"},
    {"colonne": "client", "operateur": "vide", "cible": "colonne", "valeur": "x", "ton": "neutre"},
])
check("règles valides acceptées et normalisées",
      [(r["cible"], r["valeur"]) for r in ok_regles],
      [("valeur", "0"), ("colonne", "expedition"), ("aujourdhui", "0"), ("valeur", "non"), ("valeur", "")])


def refusee(regle):
    try:
        mef.valider([regle])
    except mef.RegleInvalide:
        return True
    return False


check("colonne inconnue refusée", refusee({"colonne": "x; DROP", "operateur": "gt", "valeur": "0", "ton": "warn"}), True)
check("opérateur d'un autre type refusé", refusee({"colonne": "qte", "operateur": "contient", "valeur": "1", "ton": "warn"}), True)
check("nombre attendu", refusee({"colonne": "qte", "operateur": "gt", "valeur": "abc", "ton": "warn"}), True)
check("colonne de comparaison d'un autre type refusée",
      refusee({"colonne": "qte", "operateur": "gt", "cible": "colonne", "valeur": "expedition", "ton": "warn"}), True)
check("« aujourd'hui » réservé aux dates",
      refusee({"colonne": "qte", "operateur": "gt", "cible": "aujourdhui", "valeur": "1", "ton": "warn"}), True)
check("couleur hors thème refusée", refusee({"colonne": "qte", "operateur": "gt", "valeur": "1", "ton": "#ff0000"}), True)
try:
    mef.valider([dict(ok_regles[0]) for _ in range(mef.ADV_MEF_MAX_REGLES + 1)])
    trop = False
except mef.RegleInvalide:
    trop = True
check("plafond de règles", trop, True)

# ── 6. Stock « probable » : production finie, pas rentrée dans MyStock ───────
# La logistique ne met pas toujours en stock ce qui part directement. Prod
# faite + étiquettes de fin de production qui couvrent la ligne = préparable.
miroir.ERP_MIRROR_DB = os.path.join(dossier, "miroir.db")   # rebranché après le §4
m = sqlite3.connect(miroir.ERP_MIRROR_DB)
m.execute("INSERT INTO cde_entete(numero, rs, amjc) VALUES (9930004, 'CLIENT E', ?)", (jour(-3),))
m.executemany("""INSERT INTO cde_ligne(numero, ligne, lpos, qte, qtep, amje, amjl, orig, code1, code2, des1)
                 VALUES (?,?,?,?,?,?,?,?,?,?,?)""", [
    (9930004, 1, 0, 1000, 1000, jour(2), jour(3), 1, "400", "0004", "Etiquette E"),
    (9930004, 2, 0, 10, 10, jour(2), jour(3), 1, "500", "0005", "Etiquette F en cartons"),
    (9930004, 3, 0, 500, 500, jour(3), jour(4), 1, "400", "0004", "Etiquette E, suite"),
])
m.commit()
m.close()
b = sqlite3.connect(miroir.DB_PATH)
for col in ("no_dossier TEXT", "quantite_traitee REAL", "operateur TEXT",
            "metrage_total_debut REAL", "metrage_total_fin REAL"):
    b.execute("ALTER TABLE production_data ADD COLUMN " + col)
b.execute("ALTER TABLE planning_entries ADD COLUMN etiquettes_par_carton INTEGER")
b.execute("INSERT INTO produits(id, reference, designation, unite) VALUES (5, '500/0005', 'Etiquette F', 'carton')")
b.executemany("""INSERT INTO planning_entries(id, reference, numero_of, ref_produit, statut,
                 planned_start, planned_end, machine_id) VALUES (?,?,?,?,?,?,?,1)""", [
    (40, "9930004 - L1", "9930004 - L1", "400/0004", "termine", jour(-2), jour(-2, "12:00:00")),
    (41, "9930004 - L2", "9930004 - L2", "500/0005", "termine", jour(-2), jour(-2, "12:00:00")),
])
for pe, dos in ((40, "9930004 - L1"), (41, "9930004 - L2")):
    b.executemany("""INSERT INTO production_data(planning_entry_id, no_dossier, operation_code, date_operation,
                     est_annule, operateur, quantite_traitee, metrage_total_debut, metrage_total_fin)
                     VALUES (?,?,?,?,0,'OP',?,?,?)""", [
        (pe, dos, "01", jour(-2)[:10] + "T08:00:00", None, 0, None),
        (pe, dos, "89", jour(-2)[:10] + "T12:00:00", 1200, None, 500),
    ])
b.commit()
b.close()
d = adv.construire()
par = {l["cle"]: l for l in d["lignes"]}
E1, F, E3 = par["9930004-1"], par["9930004-2"], par["9930004-3"]
print("\nStock probable")
check("E1 : prod faite, 1 200 produites pour 1 000 : stock probable",
      (E1["etapes"]["prod"]["valeur"], E1["etapes"]["stock"]["valeur"]), ("oui", "probable"))
check("E1 : sortie de prod et plus rien à fabriquer", (E1["stock"]["sortie_prod"], E1["a_fabriquer"]), (1000.0, 0.0))
check("E1 : le stock ne bloque plus, ni le BAT (prod faite)", E1["bloquante"], "prepa")
check("E1 : sans BAT dans MyBAT, la prod faite vaut BAT bon",
      (E1["etapes"]["bat"]["valeur"], "production lancée" in E1["etapes"]["bat"]["detail"]), ("oui", True))
check("E3 : le même dossier ne sert pas deux fois — les 200 restantes, en stock partiel (manque 300)",
      (E3["etapes"]["stock"]["valeur"], E3["stock"].get("sortie_prod"), E3["a_fabriquer"]), ("en_cours", 200.0, 300.0))
check("F : cartons sans « étiquettes par carton », on ne devine pas", F["etapes"]["stock"]["valeur"], "non")
p = adv.prepa(horizon=10)
check("E1 se prépare", {l["cle"]: l["groupe"] for l in p["lignes"]}.get("9930004-1"), "preparable")
b = sqlite3.connect(miroir.DB_PATH)
b.execute("UPDATE planning_entries SET etiquettes_par_carton = 100 WHERE id = 41")
b.commit()
b.close()
F = {l["cle"]: l for l in adv.construire()["lignes"]}["9930004-2"]
check("F : 1 200 étiquettes à 100 par carton couvrent 10 cartons", F["etapes"]["stock"]["valeur"], "probable")
# Marge : 95 % du reste suffisent (la gâche d'un tirage ne bloque pas).
def _produit_e(q):
    b = sqlite3.connect(miroir.DB_PATH)
    b.execute("UPDATE production_data SET quantite_traitee=? WHERE planning_entry_id=40 AND operation_code='89'", (q,))
    b.commit()
    b.close()
    return {l["cle"]: l for l in adv.construire()["lignes"]}["9930004-1"]
E1 = _produit_e(960)
check("960 pour 1 000 (96 %) : probable, 960 en sortie de prod",
      (E1["etapes"]["stock"]["valeur"], E1["stock"]["sortie_prod"]), ("probable", 960.0))
check("le détail dit la couverture", "96 % du reste" in E1["etapes"]["stock"]["detail"], True)
E1 = _produit_e(900)
check("900 pour 1 000 (90 %) : pas « probable », stock partiel en sortie de prod (21/12/2026)",
      (E1["etapes"]["stock"]["valeur"], E1["stock"].get("sortie_prod")), ("en_cours", 900.0))
_produit_e(1200)
b = sqlite3.connect(miroir.DB_PATH)
b.execute("""INSERT INTO adv_forcages(numero, ligne, etape, valeur, maj_le, maj_par)
             VALUES ('9930004', 1, 'stock', 'non', ?, 'ADV')""", (jour(0),))
b.commit()
b.close()
E1 = {l["cle"]: l for l in adv.construire()["lignes"]}["9930004-1"]
check("un forçage de l'ADV prime sur « probable »", (E1["etapes"]["stock"]["valeur"], E1["etapes"]["stock"]["force"]),
      ("non", True))

# ── 7. Préparations urgentes et bulles du portail ───────────────────────────
print("\nUrgences")
spec_u = importlib.util.spec_from_file_location("mig_urg", "app/core/migrations/2026_11_24_adv_urgences.py")
mig_u = importlib.util.module_from_spec(spec_u)
spec_u.loader.exec_module(mig_u)
b = sqlite3.connect(miroir.DB_PATH)
mig_u.appliquer(b)
mig_u.appliquer(b)                    # rejouable
b.execute("INSERT INTO adv_urgences(numero, ligne, maj_le, maj_par) VALUES ('9930003', 1, ?, 'ADV')", (jour(0),))
b.commit()
b.close()
p = adv.prepa(horizon=4)
par_p = {l["cle"]: l for l in p["lignes"]}
check("marquée par l'ADV : urgente, avec son auteur", par_p["9930003-1"]["urgence"], "Marquée urgente par ADV")
check("une ligne marquée (expédition à J+4) reste visible sur un horizon d'un jour",
      "9930003-1" in {l["cle"] for l in adv.prepa(horizon=1)["lignes"]}, True)
J = AUJ
check("calcul : préparable, expédition demain → urgente",
      bool(adv.urgence({"expedition": (J + timedelta(days=1)).isoformat()}, "preparable", J)), True)
check("calcul : préparable, expédition dans 3 jours → non",
      adv.urgence({"expedition": (J + timedelta(days=3)).isoformat()}, "preparable", J), None)
check("calcul : en retard mais en attente de prod → non (rien à préparer)",
      adv.urgence({"expedition": (J - timedelta(days=2)).isoformat()}, "attente", J), None)
check("une prépa prête n'est plus urgente",
      adv.urgence({"urgente_manuelle": True, "expedition": None}, "pretes", J), None)
bd = adv.badges()
d = adv.construire()
check("bulle logistique = urgences de la Prépa", bd["urgentes"],
      sum(1 for l in d["lignes"] if adv.urgence(l, adv.groupe_prepa(l), J)))
check("bulle administration = commandes en retard de la tuile du carnet",
      bd["retard_commandes"], d["compteurs"]["retard"]["commandes"])
check("lignes en retard et sous 7 jours gardées pour l'infobulle",
      (bd["retard"], bd["semaine"]), (d["compteurs"]["retard"]["lignes"], d["compteurs"]["semaine"]["lignes"]))

# ── 8. Historique des préparations déjà faites ──────────────────────────────
print("\nHistorique")
b = sqlite3.connect(miroir.DB_PATH)
b.execute("DELETE FROM adv_prepas")
b.executemany("INSERT INTO adv_prepas(numero, ligne, statut, maj_le, maj_par) VALUES (?, ?, ?, ?, 'LOG')", [
    ("9930003", 1, "prete", jour(0, "10:00:00")),      # dans le carnet, pas partie
    ("9930001", 1, "prete", jour(-1, "08:00:00")),     # son départ est parti
    ("9930003", 2, "prete", jour(-2, "09:00:00")),     # sortie du carnet (soldée)
    ("9930002", 2, "prete", jour(-40, "09:00:00")),    # hors des 30 jours
    ("9930002", 1, "en_cours", jour(0, "11:00:00")),   # pas encore faite
])
b.execute("UPDATE expe_departs SET parti_le = ? WHERE id = 100", (jour(-1, "16:00:00"),))
b.commit()
b.close()
hst = adv.historique_prepa(30)
check("les prêtes des 30 jours, la plus récente en tête", [l["cle"] for l in hst["lignes"]],
      ["9930003-1", "9930001-1", "9930003-2"])
par_h = {l["cle"]: l for l in hst["lignes"]}
check("encore au carnet : en attente de départ", par_h["9930003-1"]["situation"], "attente_depart")
check("départ parti : la ligne a quitté la Prépa, l'historique la garde",
      (par_h["9930001-1"]["situation"], par_h["9930001-1"]["situation_label"][:9]), ("parti", "Parti le "))
check("sortie du carnet : client et article relus dans le miroir",
      tuple(par_h["9930003-2"][k] for k in ("situation", "client", "article", "qte")),
      ("sortie", "CLIENT C", "200/0002", 10.0))
check("auteur et date de la prépa", (par_h["9930003-1"]["prete_par"], par_h["9930003-1"]["prete_le"][:10]),
      ("LOG", jour(0)[:10]))
check("sur 90 jours, la plus ancienne revient", len(adv.historique_prepa(90)["lignes"]), 4)
check("partie : absente de l'onglet Prépa", "9930001-1" in {l["cle"] for l in adv.prepa(horizon=30)["lignes"]}, False)

# ── 9. Planning de prépa : le jour où préparer ──────────────────────────────
print("\nJour de prépa")
from datetime import date as _d  # noqa: E402
check("jour ouvré avant un lundi = vendredi", adv.jour_ouvre_avant(_d(2026, 11, 30)).isoformat(), "2026-11-27")
check("jour ouvré avant un mercredi = mardi", adv.jour_ouvre_avant(_d(2026, 11, 25)).isoformat(), "2026-11-24")
LUNDI = _d(2026, 11, 23)
check("expédition jeudi → préparée mercredi",
      adv.jour_prepa({"expedition": "2026-11-26"}, LUNDI), ("2026-11-25", "expedition"))
check("un enlèvement prévu prime sur l'expédition",
      adv.jour_prepa({"expedition": "2026-11-27", "departs": [{"date_enlevement": "2026-11-25", "parti_le": None}]}, LUNDI),
      ("2026-11-24", "enlevement"))
check("un enlèvement déjà parti ne compte pas",
      adv.jour_prepa({"expedition": "2026-11-27", "departs": [{"date_enlevement": "2026-11-25", "parti_le": "2026-11-25"}]}, LUNDI),
      ("2026-11-26", "expedition"))
check("en retard → aujourd'hui", adv.jour_prepa({"expedition": "2026-11-20"}, LUNDI), ("2026-11-23", "expedition"))
check("expédition demain → aujourd'hui", adv.jour_prepa({"expedition": "2026-11-24"}, LUNDI), ("2026-11-23", "expedition"))
check("jour fixé par l'ADV", adv.jour_prepa({"expedition": "2026-11-27", "jour_manuel": "2026-11-24"}, LUNDI),
      ("2026-11-24", "manuel"))
check("jour fixé dépassé → aujourd'hui", adv.jour_prepa({"expedition": "2026-11-27", "jour_manuel": "2026-11-20"}, LUNDI),
      ("2026-11-23", "manuel"))
check("sans date", adv.jour_prepa({"expedition": None}, LUNDI), (None, "sans_date"))
spec_j = importlib.util.spec_from_file_location("mig_jours", "app/core/migrations/2026_11_24_adv_prepa_jours.py")
mig_j = importlib.util.module_from_spec(spec_j)
spec_j.loader.exec_module(mig_j)
b = sqlite3.connect(miroir.DB_PATH)
mig_j.appliquer(b)
mig_j.appliquer(b)                    # rejouable
b.execute("DELETE FROM adv_prepas")
b.execute("INSERT INTO adv_prepa_jours(numero, ligne, jour, maj_le, maj_par) VALUES ('9930003', 1, ?, ?, 'ADV')",
          ((AUJ + timedelta(days=3)).isoformat(), jour(0)))
b.commit()
b.close()
par_p = {l["cle"]: l for l in adv.prepa(horizon=30)["lignes"]}
check("le jour fixé par l'ADV remonte dans la Prépa",
      (par_p["9930003-1"]["jour_prepa"], par_p["9930003-1"]["jour_source"]), ((AUJ + timedelta(days=3)).isoformat(), "manuel"))
check("chaque ligne de la Prépa a un jour (ou None sans date)",
      all("jour_prepa" in l for l in par_p.values()), True)

# ── 10. Adresse de livraison : ce qui part ensemble ─────────────────────────
print("\nAdresse de livraison")
check("sans adresse dans le miroir : clé vide",
      [l["destination"]["cle"] for l in adv.construire()["lignes"]][:1], [""])
m = sqlite3.connect(miroir.ERP_MIRROR_DB)
for c in adv.ADRESSE_LIVRAISON:
    m.execute("ALTER TABLE cde_ligne ADD COLUMN %s TEXT" % c)
m.execute("UPDATE cde_ligne SET lrs='CLIENT B', ladr1='1 rue des Lilas', lcp='69007', lville='LYON', lpays='FR' WHERE numero=9930002")
m.execute("UPDATE cde_ligne SET lrs='client  b', ladr1='1 RUE DES LILAS', lcp='69007', lville='Lyon', lpays='FR' WHERE numero=9930002 AND ligne=2")
m.commit()
m.close()
par_d = {l["cle"]: l for l in adv.construire()["lignes"]}
dest = par_d["9930002-1"]["destination"]
check("adresse de la ligne lue dans cde_ligne", (dest["rs"], dest["adr1"], dest["cp"], dest["ville"], dest["pays"]),
      ("CLIENT B", "1 rue des Lilas", "69007", "LYON", "FR"))
check("même adresse à la casse et aux espaces près : même clé",
      par_d["9930002-1"]["destination"]["cle"] == par_d["9930002-2"]["destination"]["cle"] != "", True)
check("autre commande sans adresse : clé différente",
      par_d["9930001-1"]["destination"]["cle"] != dest["cle"], True)

# ── 11. Infos de suivi ──────────────────────────────────────────────────────
print("\nInfos de suivi")
check("sans table : aucune info, pas d'erreur", par_d["9930001-1"]["infos"], [])
_migrer("2026_11_25_adv_infos.py")
b = sqlite3.connect(miroir.DB_PATH)
b.executemany("INSERT INTO adv_infos(numero, ligne, texte, cree_le, cree_par) VALUES (?,?,?,?,?)", [
    ("9930001", 1, "Attente retour BAT client", jour(-1), "ADV"),
    ("9930001", 1, "BAT reçu, production lancée", jour(0), "ADV"),
    ("9930002", 2, "Palette bloquée", jour(0), "ADV"),
])
b.commit()
b.close()
par_i = {l["cle"]: l for l in adv.construire()["lignes"]}
check("le fil d'une ligne, le plus récent en tête",
      [x["texte"] for x in par_i["9930001-1"]["infos"]], ["BAT reçu, production lancée", "Attente retour BAT client"])
check("l'info reste sur SA ligne", ([x["texte"] for x in par_i["9930002-2"]["infos"]], par_i["9930002-1"]["infos"]),
      (["Palette bloquée"], []))
check("la Prépa porte aussi les infos",
      all("infos" in l for l in adv.prepa(horizon=30)["lignes"]), True)

# ── 12. Mise en forme : autre colonne, ligne, palette élargie ───────────────
print("\nMise en forme : colorer ailleurs, palette")
r2 = mef.valider([
    {"colonne": "expedition", "operateur": "lt", "cible": "aujourdhui", "valeur": "0", "ton": "rouge-1", "appliquer": "ligne"},
    {"colonne": "etape_bat", "operateur": "eq", "valeur": "non", "ton": "violet-3", "appliquer": "client", "rendu": "texte"},
    {"colonne": "qte", "operateur": "gt", "valeur": "0", "ton": "warn", "appliquer": "qte"},
    {"colonne": "info", "operateur": "non_vide", "ton": "jaune-2", "appliquer": "ligne"},
])
check("appliquer / rendu normalisés (même colonne = vide)",
      [(r["ton"], r["appliquer"], r["rendu"]) for r in r2],
      [("rouge-1", "ligne", "fond"), ("violet-3", "client", "texte"), ("warn", "", "fond"), ("jaune-2", "ligne", "fond")])
check("nuance hors palette refusée", refusee({"colonne": "qte", "operateur": "gt", "valeur": "1", "ton": "rouge-4"}), True)
check("teinte inconnue refusée", refusee({"colonne": "qte", "operateur": "gt", "valeur": "1", "ton": "fuchsia-1"}), True)
check("colonne à colorer inconnue refusée",
      refusee({"colonne": "qte", "operateur": "gt", "valeur": "1", "ton": "warn", "appliquer": "x; DROP"}), True)
check("rendu inconnu refusé", refusee({"colonne": "qte", "operateur": "gt", "valeur": "1", "ton": "warn", "rendu": "clignotant"}), True)
ref = mef.referentiel()
check("le référentiel sert teintes, nuances et rendus",
      (len(ref["teintes"]) >= 12, [n["cle"] for n in ref["nuances"]], [r["cle"] for r in ref["rendus"]]),
      (True, ["1", "2", "3"], ["fond", "texte"]))
_migrer("2026_11_20_adv_mises_en_forme.py")
_migrer("2026_11_25_adv_mef_appliquer.py")
b = sqlite3.connect(miroir.DB_PATH)
b.row_factory = sqlite3.Row
relu = mef.enregistrer(b, r2, jour(0), "ADV")
b.close()
check("enregistrées puis relues avec leur cible et leur rendu",
      [(r["ton"], r["appliquer"], r["rendu"]) for r in relu], [(r["ton"], r["appliquer"], r["rendu"]) for r in r2])

# ── 13. Tolérance de quantité, lue sur l'OF ─────────────────────────────────
print("\nTolérance de l'OF")
check("pourcentage extrait du champ importé",
      [adv.tolerance_pct(t) for t in ("0% Autres cartons", "10,5 % Autres cartons", "Autres cartons", None)],
      [0.0, 10.5, None, None])
check("sans table des OF : non renseignée",
      {l["cle"]: l["tolerance"] for l in adv.construire()["lignes"]}.get("9930001-1"), None)
b = sqlite3.connect(miroir.DB_PATH)
b.executescript("""
CREATE TABLE of_imports(id INTEGER PRIMARY KEY, of_numero TEXT, reference TEXT,
    tolerance TEXT, invalide_at TEXT);
INSERT INTO of_imports(id, of_numero, reference, tolerance, invalide_at) VALUES
    (1, '9930001 - L1', '100/0001', '10% Autres cartons', NULL),
    (2, '9930001', NULL, '0% Autres cartons', NULL),
    (3, '9930002 - L2', NULL, '0 % Autres cartons', NULL),
    (4, '9930002', '100/0001', '5%', '2026-11-01'),
    (5, 'Rel 9930003', '999/0001', '0%', NULL),
    (6, '9930003', '200/0002', 'Autres cartons', NULL);
UPDATE planning_entries SET of_import_id = 1 WHERE id = 10;
""")
b.commit()
b.close()
tol = {l["cle"]: l["tolerance"] for l in adv.construire()["lignes"]}
check("l'OF du dossier de la ligne l'emporte sur un OF plus récent",
      tol["9930001-1"], {"pct": 10.0, "of": "9930001 - L1"})
check("sans OF au dossier : l'OF qui cite la commande et sa ligne",
      tol["9930002-2"], {"pct": 0.0, "of": "9930002 - L2"})
check("OF invalidé ou d'une autre ligne : non renseignée", tol["9930002-1"], None)
check("OF d'un autre article, ou sans pourcentage : non renseignée", tol["9930003-1"], None)

# ── Ligne partielle : « En cours » au sens du TDB Commandes de RVGI ──────────
# Une ligne passe « partielle » (lpos 1) dès son premier BL. RVGI la garde
# dans « En cours » ; le carnet l'écartait (relevé du 30/11/2026, 4 lignes).
# Les vieux reliquats « partielle » sans BL restent dehors.
print("\nLigne partielle")
m = sqlite3.connect(miroir.ERP_MIRROR_DB)
m.execute("INSERT INTO cde_entete(numero, rs, amjc) VALUES (9930007, 'CLIENT P', ?)", (jour(-15),))
m.executemany("""INSERT INTO cde_ligne(numero, ligne, lpos, qte, qtep, amje, amjl, orig, code1, code2, des1)
                 VALUES (?,?,?,?,?,?,?,?,?,?,?)""", [
    (9930007, 1, 1, 1000, 1000, jour(-1), jour(1), 1, "700", "0007", "Entamée par un BL"),
    (9930007, 2, 1, 50, 50, jour(-900), jour(-900), 255, "700", "0008", "Reliquat sans BL"),
])
m.execute("INSERT INTO liv_entete(numero) VALUES (507)")
m.execute("INSERT INTO liv_ligne(numero, numcde, lignecde, qte) VALUES (507, 9930007, 1, 400)")
m.commit()
m.close()
par = {l["cle"]: l for l in adv.construire()["lignes"]}
check("partielle entamée par un BL : au carnet", "9930007-1" in par, True)
check("son reste à livrer", par.get("9930007-1", {}).get("reste"), 600.0)
check("reliquat partielle sans BL : écarté", "9930007-2" in par, False)

# ── Sous-traitance : la Prod suit la commande passée au sous-traitant ──────
# Ligne de commande fournisseur de type 1 (article acheté) ; elle cite la
# commande client dans `nref` (« CdeClt:… », « ARC SIFA … »). Réceptions :
# lif_ligne, sur le couple (numero, ligne).
print("\nSous-traitance")
m = sqlite3.connect(miroir.ERP_MIRROR_DB)
m.executescript("""
CREATE TABLE cdf_entete(id INTEGER PRIMARY KEY, numero INTEGER, rs TEXT, amjc TEXT, nref TEXT);
CREATE TABLE cdf_ligne(id INTEGER PRIMARY KEY, numero INTEGER, ligne INTEGER, type INTEGER, code1 TEXT, code2 TEXT,
                       qte REAL, lpos INTEGER, amjl TEXT, nref TEXT);
CREATE TABLE lif_ligne(id INTEGER PRIMARY KEY, numero INTEGER, ligne INTEGER, qte REAL, amjl TEXT);
""")
m.executemany("INSERT INTO cde_entete(numero, rs, amjc) VALUES (?,?,?)",
              [(9930008, "CLIENT ST", jour(-10)), (9930009, "CLIENT ST2", jour(-10)), (9930010, "CLIENT ST3", jour(-10))])
m.executemany("""INSERT INTO cde_ligne(numero, ligne, lpos, qte, qtep, amje, amjl, orig, code1, code2, des1)
                 VALUES (?,?,?,?,?,?,?,?,?,?,?)""", [
    (9930008, 1, 0, 1000, 1000, jour(3), jour(4), 3, "800", "0001", "Commandée, pas reçue"),
    (9930008, 2, 0, 1000, 1000, jour(6), jour(7), 3, "800", "0002", "Reçue en partie"),
    (9930009, 1, 0, 500, 500, jour(2), jour(3), 3, "800", "0003", "Reçue, pas en stock"),
    (9930009, 2, 0, 200, 200, jour(2), jour(3), 3, "800", "0004", "Sans commande fournisseur"),
    (9930010, 1, 0, 300, 300, jour(8), jour(9), 1, "800", "0005", "Origine fab mais sous-traitée"),
    (9930010, 2, 0, 300, 300, jour(8), jour(9), 3, "800", "0006", "Commande fournisseur sans n° client"),
    (9930010, 3, 0, 300, 300, jour(8), jour(9), 1, "800", "0007", "Matière achetée pour la commande"),
])
m.executemany("INSERT INTO cdf_entete(numero, rs, amjc, nref) VALUES (?,?,?,?)", [
    (900, "SOUS-TRAITANT A", jour(-5), "CdeClt:9930008"), (901, "SOUS-TRAITANT A", jour(-5), None),
    (902, "SOUS-TRAITANT B", jour(-9), None), (903, "SOUS-TRAITANT B", jour(-4), None),
    (904, "SOUS-TRAITANT C", jour(-4), "Offre 12"), (905, "PAPETIER", jour(-4), "CdeClt:9930010"),
])
m.executemany("""INSERT INTO cdf_ligne(numero, ligne, type, code1, code2, qte, lpos, amjl, nref)
                 VALUES (?,?,?,?,?,?,?,?,?)""", [
    (900, 1, 1, "800", "0001", 1000, 0, jour(5), "CdeClt:9930008"),
    (901, 1, 1, "800", "0002", 1000, 0, jour(5), "ARC SIFA 9930008"),
    (902, 1, 1, "800", "0003", 500, 2, jour(-2), "AR 9930009"),
    (903, 1, 1, "800", "0005", 300, 0, jour(6), "CdeClt:9930010"),
    (904, 1, 1, "800", "0006", 300, 0, jour(6), "Offre 12"),
    (905, 1, 5, "800", "0007", 300, 0, jour(6), "CdeClt:9930010"),      # matière, pas de la sous-traitance
])
m.executemany("INSERT INTO lif_ligne(numero, ligne, qte, amjl) VALUES (?,?,?,?)",
              [(901, 1, 400, jour(-1)), (902, 1, 500, jour(-1))])
m.commit()
m.close()
d = adv.construire()
par = {l["cle"]: l for l in d["lignes"]}
S1, S2, S3, S4, S5, S6, S7 = (par[k] for k in ("9930008-1", "9930008-2", "9930009-1", "9930009-2",
                                               "9930010-1", "9930010-2", "9930010-3"))
p1 = S1["etapes"]["prod"]
check("commandée : Prod en cours, chez qui", (p1["valeur"], p1.get("st"), "SOUS-TRAITANT A" in p1["detail"]), ("en_cours", True, True))
check("commandée : fin de prod = livraison prévue du sous-traitant",
      (S1["fin_prod"], S1["fin_prod_reelle"]), (jour(5)[:10], False))
check("commandée : le BAT est réputé bon", ("sous-traitance commandée" in S1["etapes"]["bat"]["detail"]), True)
p2 = S2["etapes"]["prod"]
check("reçue en partie : en cours, jauge à la part reçue", (p2["valeur"], p2.get("jauge")), ("en_cours", 0.4))
p3, s3 = S3["etapes"]["prod"], S3["etapes"]["stock"]
check("reçue : Prod faite", p3["valeur"], "oui")
check("reçue, pas dans MyStock : stock probable, réception ST",
      (s3["valeur"], S3["stock"].get("reception_st"), S3["stock"].get("sortie_prod"), S3["a_fabriquer"]),
      ("probable", True, 500.0, 0.0))
check("reçue : la ligne se prépare", adv.groupe_prepa(S3), "preparable")
check("origine sous-traitance sans commande fournisseur : Prod à faire",
      (S4["etapes"]["prod"]["valeur"], S4["sous_traitance"]["commandes"]), ("non", []))
check("origine fabrication mais commande fournisseur qui la cite : sous-traitée",
      (S5["sous_traitance"] is not None, S5["etapes"]["prod"].get("st")), (True, True))
check("commande sans n° client : rattachée par l'article",
      (S6["sous_traitance"]["rattachement"], [c["numero"] for c in S6["sous_traitance"]["commandes"]]), ("article", ["904"]))
check("matière achetée pour la commande (type 5) : pas de la sous-traitance", S7["sous_traitance"], None)
check("compteur sous-traitance", d["compteurs"]["sous_traitance"]["lignes"], 6)

# ── Unités : la quantité de la ligne est dans l'unité de vente RVGI ─────────
# Relevé du 21/12/2026 : 9933012-1, 4 200 000 « au mille » (= étiquettes),
# article compté en bobines de 500 dans MyStock. Le carnet affichait
# « 4 200 000 bobines » et comparait des bobines à des étiquettes.
print("\nUnités")
m = sqlite3.connect(miroir.ERP_MIRROR_DB)
m.executescript("""
ALTER TABLE cde_ligne ADD COLUMN cuv TEXT;
CREATE TABLE fic_uv(id INTEGER PRIMARY KEY, code TEXT, lib1 TEXT, nombre REAL);
INSERT INTO fic_uv(code, lib1, nombre) VALUES ('11', 'Mille', 1000), ('1', 'Carton', 1), ('5', 'Bobine', 1), ('15', 'Unité', 1);
""")
m.execute("INSERT INTO cde_entete(numero, rs, amjc) VALUES (9930011, 'CLIENT U', ?)", (jour(-5),))
m.executemany("""INSERT INTO cde_ligne(numero, ligne, lpos, qte, qtep, amje, amjl, orig, code1, code2, des1, cuv)
                 VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", [
    (9930011, 1, 0, 10000, 10000, jour(4), jour(5), 1, "900", "0001", "Au mille, stock en bobines", "11"),
    (9930011, 2, 0, 10000, 10000, jour(4), jour(5), 1, "900", "0002", "Au mille, bobines sans conditionnement", "11"),
    (9930011, 3, 0, 1000, 1000, jour(4), jour(5), 1, "900", "0003", "Production finie sous la commande", "11"),
])
m.commit()
m.close()
b = sqlite3.connect(miroir.DB_PATH)
b.executemany("INSERT INTO produits(id, reference, designation, unite) VALUES (?,?,?,?)", [
    (90, "900/0001", "Etiquette 45 x 83 | Bobine de 500 étiquettes, M. 40", "bobine"),
    (91, "900/0002", "Etiquette sans conditionnement", "bobine"),
])
b.executemany("INSERT INTO lots_stock(id, produit_id, emplacement, quantite_restante, date_entree) VALUES (?,?,?,?,?)",
              [(90, 90, "U-01", 8, jour(-3)[:10]), (91, 91, "U-02", 8, jour(-3)[:10])])
b.execute("""INSERT INTO planning_entries(id, reference, numero_of, ref_produit, statut, planned_start, planned_end, machine_id)
             VALUES (90, '9930011 - L3', '9930011 - L3', '900/0003', 'termine', ?, ?, 1)""", (jour(-2), jour(-2, "12:00:00")))
b.executemany("""INSERT INTO production_data(planning_entry_id, no_dossier, operation_code, date_operation,
                 est_annule, operateur, quantite_traitee) VALUES (?,?,?,?,0,'OP',?)""", [
    (90, "9930011 - L3", "01", jour(-2)[:10] + "T08:00:00", None),
    (90, "9930011 - L3", "89", jour(-2)[:10] + "T12:00:00", 870),
])
b.commit()
b.close()
par = {l["cle"]: l for l in adv.construire()["lignes"]}
U1, U2, U3 = par["9930011-1"], par["9930011-2"], par["9930011-3"]
check("unité de la commande : « au mille » = étiquettes, pas l'unité MyStock",
      (U1["stock"]["unite"], U1["stock"]["unite_stock"]), ("étiquette", "bobine"))
check("8 bobines de 500 = 4 000 étiquettes attribuées",
      (U1["stock"]["alloue"], U1["a_fabriquer"], U1["etapes"]["stock"]["valeur"]), (4000.0, 6000.0, "en_cours"))
check("l'emplacement garde l'unité de MyStock",
      [(e["emplacement"], e["quantite"], e.get("quantite_stock")) for e in U1["stock"]["emplacements"]],
      [("U-01", 4000.0, 8.0)])
check("bobines sans « de N étiquettes » : rien d'attribué, et on dit pourquoi",
      (U2["stock"]["alloue"], U2["etapes"]["stock"]["valeur"], "conversion inconnue" in U2["etapes"]["stock"]["detail"]),
      (0.0, "non", True))
s3 = U3["etapes"]["stock"]
check("production terminée à 87 % : stock partiel en sortie de prod",
      (U3["etapes"]["prod"]["valeur"], s3["valeur"], U3["stock"].get("sortie_prod"), U3["a_fabriquer"]),
      ("oui", "en_cours", 870.0, 130.0))
check("et la ligne va dans « Stock partiel » de la Prépa", adv.groupe_prepa(U3), "partiel")

# ── Qui suit quoi : l'opérateur RVGI de la commande, ou la personne à qui on l'a confiée
print("\nQui suit quoi")
from app.services import adv_suivi  # noqa: E402
check("sans opérateur dans le miroir : personne", {l["suivi"] is None for l in adv.construire()["lignes"]}, {True})
m = sqlite3.connect(miroir.ERP_MIRROR_DB)
m.executescript("""
ALTER TABLE cde_entete ADD COLUMN operateur INTEGER;
UPDATE cde_entete SET operateur = 57 WHERE numero = 9930001;
UPDATE cde_entete SET operateur = 4 WHERE numero IN (9930002, 9930003);
UPDATE cde_entete SET operateur = 0 WHERE numero = 9930004;
""")
m.commit()
m.close()
d = adv.construire()
par = {l["cle"]: l for l in d["lignes"]}
check("opérateur pas encore relié (base sans les tables) : suivie par personne",
      (par["9930001-1"]["operateur"], par["9930001-1"]["suivi"], d["suiveurs"]), (57, None, []))
check("opérateur à 0 : non renseigné", par["9930004-1"]["operateur"], None)


def _migration(fichier):
    spec = importlib.util.spec_from_file_location("mig_sv", "app/core/migrations/" + fichier)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mig = _migration("2026_12_23_adv_suiveurs.py")
sans = _migration("2026_12_24_adv_sans_suivi.py")
b = sqlite3.connect(miroir.DB_PATH)
mig.appliquer(b)
mig.appliquer(b)                      # rejouable
b.execute("CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, nom TEXT, role TEXT, actif INTEGER)")
b.executemany("INSERT INTO users(id, nom, role, actif) VALUES (?,?,?,1)",
              [(101, "Anne-Lise Martin", "administration_ventes"), (102, "Bob Durand", "administration_ventes"),
               (103, sans.DEPART[0], "administration_ventes"), (104, "Zoé Sans Commande", "administration_ventes"),
               (105, "Direction Test", "direction")])
sans.appliquer(b)
check("départ : l'ADV qui ne suit rien est écarté", b.execute("SELECT user_id FROM adv_sans_suivi").fetchall(), [(103,)])
b.execute("DELETE FROM adv_sans_suivi")
sans.appliquer(b)
check("rejouée : ne ré-écarte pas quelqu'un qu'on a remis", b.execute("SELECT COUNT(*) FROM adv_sans_suivi").fetchone()[0], 0)
b.execute("INSERT INTO adv_sans_suivi(user_id, maj_le) VALUES (103, 'x')")
b.executemany("INSERT INTO adv_operateurs(operateur, user_id, maj_le) VALUES (?,?,?)", [(57, 101, "x"), (4, 102, "x")])
b.execute("INSERT INTO adv_suiveurs(numero, user_id, maj_le, maj_par) VALUES ('9930003', 101, 'x', 'Bob')")
b.commit()
b.close()
d = adv.construire()
par = {l["cle"]: l for l in d["lignes"]}
check("opérateur relié : le compte et ses initiales",
      (par["9930001-1"]["suivi"]["nom"], par["9930001-1"]["suivi"]["initiales"]), ("Anne-Lise Martin", "AM"))
check("commande confiée : l'emporte sur l'opérateur RVGI",
      (par["9930003-1"]["suivi"]["user_id"], par["9930003-1"]["suivi"]["confiee"], par["9930003-1"]["operateur"]), (101, True, 4))
sv = {x["cle"]: x for x in d["suiveurs"]}
check("une entrée par personne qui suit, même sans commande", [x["nom"] for x in d["suiveurs"]],
      ["Anne-Lise Martin", "Bob Durand", "Zoé Sans Commande"])
check("compteurs de la personne = ses seules lignes",
      (sv["u101"]["compteurs"]["carnet"]["lignes"], sv["u101"]["compteurs"]["carnet"]["commandes"]),
      (sum(1 for l in d["lignes"] if l["numero"] in ("9930001", "9930003")), 2))
bd = adv.badges()
check("bulle : les commandes en retard de chacun, le total pour qui n'en suit aucune",
      bd["retard_par_user"], {101: sv["u101"]["compteurs"]["retard"], 102: sv["u102"]["compteurs"]["retard"]})
check("et leur somme ne dépasse pas le total",
      sum(x["commandes"] for x in bd["retard_par_user"].values()) <= bd["retard_commandes"], True)
b = sqlite3.connect(miroir.DB_PATH)
b.execute("UPDATE adv_suiveurs SET user_id = 0 WHERE numero = '9930003'")
b.execute("INSERT INTO adv_suiveurs(numero, user_id, maj_le) VALUES ('9930001', 105, 'x')")   # hors ADV
b.execute("INSERT INTO adv_suiveurs(numero, user_id, maj_le) VALUES ('9930002', 103, 'x')")   # écarté
b.commit()
b.close()
par = {l["cle"]: l["suivi"] and l["suivi"]["nom"] for l in adv.construire()["lignes"]}
check("« Personne » choisi exprès : l'emporte sur l'opérateur RVGI", par["9930003-1"], None)
check("attribuée hors ADV ou à un compte écarté : ignoré, retour à l'opérateur",
      (par["9930001-1"], par["9930002-1"]), ("Anne-Lise Martin", "Bob Durand"))
b = sqlite3.connect(":memory:")
b.row_factory = sqlite3.Row
b.execute("CREATE TABLE users(id INTEGER PRIMARY KEY, nom TEXT, role TEXT, actif INTEGER)")
b.executemany("INSERT INTO users(nom, role, actif) VALUES (?,?,?)",
              [("zoé", "administration_ventes", 1), ("Anne", "administration_ventes", None), ("Partie", "administration_ventes", 0),
               ("Technique", "administration_technique", 1), ("Patron", "direction", 1), ("Racine", "superadmin", 1),
               ("Vendeur", "commercial", 1)])
check("liste des comptes : l'administration des ventes seule, comptes actifs",
      [(c["nom"], c["suit"]) for c in adv_suivi.comptes(b, "")], [("Anne", True), ("zoé", True)])
b.close()
check("initiales", [adv_suivi.initiales(x) for x in ("Laure Petit", "Jean de La Tour", "Zoé", None)], ["LP", "JT", "Z", "?"])

print()
if ko:
    print(f"test_adv_commandes : {ko} échec(s)")
    sys.exit(1)
print("test_adv_commandes : OK")
