"""
Rentabilité : lignes de commande, quantités saisies en cumul, palier de prix.

Les cas viennent des vrais dossiers relevés le 25/12/2026. Autant de cas à NE
PAS corriger que de cas à corriger : une quantité changée à tort fausse une
marge sans que rien ne le signale.

Le dossier Evergreen 9931996 LIGNE 2-3-4 est rejoué de bout en bout : 4 lignes
de 752 000 ex, la ligne 1 produite ailleurs, les lignes 3 et 4 pas facturées.

Lancer : python3 tests/test_rentabilite_fiabilite.py
"""
import contextlib
import io
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
os.chdir(RACINE)
tmp = tempfile.mkdtemp(prefix="mysifa_rent_fiab_")
db, erp = os.path.join(tmp, "test.db"), os.path.join(tmp, "erp.db")
os.environ.update(DB_PATH=db, ERP_MIRROR_DB=erp)
import config; config.DB_PATH = db; config.ERP_MIRROR_DB = erp   # noqa: E402,E702
import database                                          # noqa: E402,F401
import app.core.database as dbmod                        # noqa: E402
dbmod.DB_PATH = db
with contextlib.redirect_stdout(io.StringIO()):
    dbmod.init_db()
from database import get_db                              # noqa: E402
from app.services import erp_mirror                      # noqa: E402
erp_mirror.ERP_MIRROR_DB = erp
from app.services import rentabilite_fiabilite as F      # noqa: E402
from app.services.rentabilite_reel import factures_rvgi, fiche_rentabilite  # noqa: E402

FAIL = []


def check(nom, cond, detail=""):
    print(f"  {'ok ' if cond else 'KO '} {nom}" + ("" if cond else f" {detail}"))
    if not cond:
        FAIL.append(nom)


print("1. Lignes citées par une référence")
for txt, attendu in (("9931996 LIGNE 2-3-4", {2, 3, 4}), ("9932681 - L2", {2}), ("9932100 L1 à L3", {1, 2, 3}),
                     ("9932100 -L3&L4-", {3, 4}), ("9932661 L2 + 9932662", {2}), ("9931765 + Stock", set()),
                     ("M.718/3 cartons", set()), ("9932610+611+612", set()), (None, set())):
    check(repr(txt), F.lignes_citees(txt) == attendu, F.lignes_citees(txt))
L = [{"ligne": i, "qte": 752000, "pun": 15.07} for i in (1, 2, 3, 4)]
check("lignes 2-3-4 retenues sur quatre", F.lignes_du_dossier(["9931996"], ["LIGNE 2-3-4"], L) == {2, 3, 4})
check("aucune ligne citée : toutes", F.lignes_du_dossier(["9931996"], ["9931996"], L) is None)
check("ligne inconnue de RVGI : on ne filtre pas", F.lignes_du_dossier(["9932681"], ["L7"], L) is None)
check("article sur une seule ligne : on ne filtre pas", F.lignes_du_dossier(["1"], ["L1"], L[1:2]) is None)
check("deux commandes : on ne filtre pas", F.lignes_du_dossier(["1", "2"], ["L1"], L) is None)
sf = lambda c, f, r=None: [x["ligne"] for x in F.lignes_a_facturer(c, f, r)]
check("lignes 3 et 4 en attente", sf(L, [{"livlg": 2}], {2, 3, 4}) == [3, 4])
check("ligne gratuite : aucune facture attendue", sf([L[0], {**L[1], "pun": 0}], [{"livlg": 1}]) == [])
check("miroir sans numéro de ligne : rien d'affirmé", sf(L, [{"livlg": None}]) == [])

P1 = [{"ligne": 1, "qte": 600000, "pun": 17.03, "lpos": 1}]
check("ligne livrée en partie : solde attendu", [(x["ligne"], x["facture"]) for x in
      F.lignes_a_facturer(P1, [{"livlg": 1, "qte": 256500}], None)] == [(1, 256500.0)])
check("ligne soldée à 91 % : finie", sf([{**P1[0], "lpos": 2}], [{"livlg": 1, "qte": 546000}]) == [])
check("ligne partielle déjà toute facturée : finie", sf(P1, [{"livlg": 1, "qte": 600000}]) == [])
check("position inconnue du miroir : rien d'affirmé", sf([{"ligne": 1, "qte": 600000, "pun": 17}], [{"livlg": 1, "qte": 256500}]) == [])

print("2. Quantités saisies en cumul (attendu au compteur, 1 ex par mètre)")
Q = lambda sessions, of=0.0: F.quantite_retenue([{"date": "2026-12-07", "qte": q, "ml": m} for q, m in sessions], 1.0, of)
for nom, s, of, attendu in (
        ("Evergreen", [(624000, 658324), (0, 512936), (268800, 211980), (537600, 631646), (2262400, 333240)], 2256000, 2262400),
        ("M.718/3", [(260000, 311909), (1260000, 1229954), (2500000, 1115387)], 1087500, 2500000),
        ("9932467 : cumul puis sessions normales", [(1487400, 1951433), (1124800, 1569110), (7474000, 2616378),
                                                    (2368000, 2849866), (155400, 328787)], 5860800, 9997400),
        ("dernière saisie égale à l'OF", [(225500, 203498), (900000, 682440)], 900000, 900000)):
    r = Q(s, of)
    check(f"{nom} : corrigé", r["qte"] == attendu and len(r["cumuls"]) == 1, r)
for nom, s, of in (
        ("deux équipes régulières", [(240000, 250000), (360000, 380000)], 600000),
        ("somme égale à l'OF", [(300000, 500000), (300000, 100000)], 600000),
        ("Marché 783, rien ne tranche", [(0, 68727), (268000, 278753), (330000, 85919)], 800000),
        ("une seule fin de production", [(500000, 100000)], 500000)):
    r = Q(s, of)
    check(f"{nom} : inchangé", r["qte"] == sum(q for q, _ in s) and not r["cumuls"], r)
r = F.quantite_retenue([{"date": "d", "qte": 10, "ml": None}, {"date": "d", "qte": 20, "ml": 1}], 1.0)
check("compteur absent : inchangé", r["qte"] == 30 and not r["cumuls"])
check("9932770 : 30 millions signalés impossibles", Q([(650000, 1259353), (30000000, 4024431)], 4000000)["impossible"])

print("3. Palier de prix")
P = [{"rang": 1, "quantite": 200000, "prix_mille": 18.83}, {"rang": 2, "quantite": 1000000, "prix_mille": 16.0},
     {"rang": 3, "quantite": 3000000, "prix_mille": 15.07}]
pal = lambda prix, q, conf=None, p=P: F.palier_retenu(p, 200000, 18.83, prix, q, conf)
check("prix de la commande d'abord", pal([15.07], 900000)["rang"] == 3)
check("sinon quantité la plus proche", pal([], 900000)["rang"] == 2 and pal([99.0], 2262400)["rang"] == 3)
check("un palier confirmé prime", pal([15.07], 2262400, 2)["rang"] == 2)
check("palier du classeur : rien ne change", pal([18.83], 3000000) is None and pal([], 210000) is None)
check("un seul prix : rien ne change", pal([15.07], 3000000, None, P[:1]) is None)
v0 = {"prix_vente": 3766.0, "cout_matiere": 10.0}
v1 = F.au_palier(v0, P[2], 2262400)
check("seul le prix de vente bouge", round(v1["prix_vente"], 2) == 34094.37 and v1["cout_matiere"] == 10.0
      and v0["prix_vente"] == 3766.0, v1)

print("4. Evergreen de bout en bout")
e = sqlite3.connect(erp)
e.executescript("""
CREATE TABLE vte_entete (numero INTEGER, corbeille INTEGER, amjf TEXT);
CREATE TABLE vte_ligne (numero INTEGER, corbeille INTEGER, livno INTEGER, livlg INTEGER, ligne INTEGER,
                        code1 TEXT, code2 TEXT, des1 TEXT, qte REAL, pun REAL, htn REAL, cuv TEXT);
CREATE TABLE cde_entete (numero INTEGER, corbeille INTEGER, amjc TEXT);
CREATE TABLE cde_ligne (numero INTEGER, corbeille INTEGER, ligne INTEGER, code1 TEXT, code2 TEXT,
                        qte REAL, pun REAL, cuv TEXT, des1 TEXT, lpos INTEGER);
INSERT INTO cde_entete VALUES (9931996, 0, '2026-09-01');
INSERT INTO vte_entete VALUES (1, 0, '2026-10-23'), (2, 0, '2026-12-11');
INSERT INTO vte_ligne VALUES (1, 0, 9931996, 1, 1, '470', '0011', 'x', 752000, 15.07, 11332.64, '11'),
                             (2, 0, 9931996, 2, 1, '470', '0011', 'x', 752000, 15.07, 11332.64, '11');
""")
e.executemany("INSERT INTO cde_ligne VALUES (9931996, 0, ?, '470', '0011', 752000, 15.07, '11', 'x', 0)", [(i,) for i in (1, 2, 3, 4)])
e.commit()
f = factures_rvgi(["9931996"], "470/0011", ["9931996 LIGNE 2-3-4"])
check("seule la facture de la ligne 2", f["montant"] == 11332.64 and [x["ligne"] for x in f["a_facturer"]] == [3, 4], f)
f = factures_rvgi(["9931996"], "470/0011", ["9931996"])
check("sans ligne citée, les deux factures", f["montant"] == 22665.28 and f["lignes_retenues"] is None, f)

SAISIES = [("2026-12-01", 624000, 5000), ("2026-12-03", 806400, 10500), ("2026-12-07", 2262400, 2250)]
with get_db() as conn:
    conn.execute("INSERT OR IGNORE INTO machines (id, nom, code, actif) VALUES (1, 'Cohésio 1', 'C1', 1)")
    conn.execute("""INSERT INTO planning_entries (id, machine_id, position, reference, client, statut, numero_of, ref_produit, laize)
                    VALUES (292, 1, 1, '9931996 LIGNE 2-3-4', 'EVERGREEN', 'termine', '9931996', '470/0011', 470)""")
    compteur = 0
    for jour, qte, ml in SAISIES:
        for h, code, lib, q, deb, fin in (("08:00:00", "01", "01 - Démarrer un dossier", 0, compteur, None),
                                          ("08:10:00", "03", "03 - Production", 0, None, None),
                                          ("12:00:00", "89", "89 - Fin de production", qte, None, compteur + ml)):
            conn.execute("""INSERT INTO production_data (operateur, date_operation, operation, operation_code, no_dossier,
                                machine, quantite_traitee, metrage_total_debut, metrage_total_fin, fin_dossier, data)
                            VALUES ('A', ?, ?, ?, '9931996 LIGNE 2-3-4', 'Cohésio 1', ?, ?, ?, 0, '{}')""",
                         (f"{jour}T{h}", lib, code, q, deb, fin))
        compteur += ml
    conn.execute("""INSERT INTO devis (id, filename, client, qte_etiquettes, metrage_production_ml, imported_at)
                    VALUES (286, 'x.xlsx', 'EVERGREEN', 200000, 1550, '2026-08-01')""")
    conn.execute("INSERT INTO rent_links (planning_entry_id, devis_id, updated_at) VALUES (292, 286, '2026-12-01')")
    for p in P:
        for lib, val in (("Quantité proposée", p["quantite"]), ("Prix au mille", p["prix_mille"])):
            conn.execute("INSERT INTO devis_indicateurs (devis_id, libelle, valeur_nombre) VALUES (286, ?, ?)",
                         (f"{lib} (palier {p['rang']})", val))
    conn.execute("""INSERT INTO planning_entries (id, machine_id, position, reference, client, statut, numero_of, ref_produit, laize)
                    VALUES (293, 1, 2, '9931996 LIGNE 1', 'EVERGREEN', 'termine', '9931996', '470/0011', 470)""")
    conn.execute("""INSERT INTO production_data (operateur, date_operation, operation, operation_code, no_dossier,
                        machine, quantite_traitee, data)
                    VALUES ('A', '2026-10-20T12:00:00', '89 - Fin de production', '89', '9931996 LIGNE 1', 'Cohésio 1', 752000, '{}')""")
    from app.services import devis_chiffrage
    valeurs = {**{c: None for c in devis_chiffrage.CHAMPS_CHIFFRAGE}, "prix_vente": 3766.0, "cout_matiere": 1500.0,
               "marge_brute": 2266.0, "prix_revient": 3500.0, "taux_horaire": 360.0, "temps_total_mn": 100.0,
               "metrage_total_ml": 1600.0, "prix_m2_corrige": 0.3}
    devis_chiffrage.enregistrer(conn, 286, {"valeurs": valeurs, "sources": {}, "erreurs": []})
    conn.commit()
    fi = fiche_rentabilite(conn, 292)
check("quantité sans le cumul", fi["quantite"]["qte"] == 2262400 and fi["quantite"]["saisie"] == 3692800, fi.get("quantite"))
check("prix du palier de la commande", (fi.get("palier") or {}).get("prix_mille") == 15.07, fi.get("palier"))
check("provisoire : factures 3 et 4 attendues", "facture des lignes 3, 4" in fi["manque"] and fi["etat"] != "complet", fi["manque"])
check("un tiers de la commande est facturé", fi["reel"]["prix_vente"] == 11332.64 and abs(
    fi["devis_ramene"]["prix_vente"] - 34094.37) < 1, fi["reel"].get("prix_vente"))
check("chaque correction est dite", all(any(m in a["message"] for a in fi["alertes"]) for m in
      ("saisie en cumul le 07/12/2026", "15,07 €/mille retenu", "lignes 3, 4 sans facture")), fi["alertes"])
check("et reprise dans « Vérifier le calcul »", any("15,07" in n for n in fi["verification"]["notes"])
      and any("total du dossier" in n for n in fi["verification"]["notes"]), fi["verification"]["notes"])

print("5. Une seule ligne, facturée en partie (9933024)")
e.execute("INSERT INTO cde_entete VALUES (9933024, 0, '2026-12-01')")
e.execute("INSERT INTO cde_ligne VALUES (9933024, 0, 1, '332', '0022', 600000, 17.03, '11', 'x', 1)")
e.execute("INSERT INTO vte_entete VALUES (3, 0, '2026-12-24')")
e.execute("INSERT INTO vte_ligne VALUES (3, 0, 9933024, 1, 1, '332', '0022', 'x', 256500, 17.03, 4368.20, '11')")
e.commit()
with get_db() as conn:
    conn.execute("""INSERT INTO planning_entries (id, machine_id, position, reference, client, statut, numero_of, ref_produit, laize)
                    VALUES (796, 1, 3, '9933024', 'TEMPOLOG', 'termine', '9933024', '332/0022', 470)""")
    for h, code, lib, q, deb, fin in (("08:00:00", "01", "01 - Démarrer un dossier", 0, 0, None),
                                      ("08:10:00", "03", "03 - Production", 0, None, None),
                                      ("16:00:00", "89", "89 - Fin de production", 608000, None, 22115)):
        conn.execute("""INSERT INTO production_data (operateur, date_operation, operation, operation_code, no_dossier, machine,
                            quantite_traitee, metrage_total_debut, metrage_total_fin, fin_dossier, data)
                        VALUES ('A', ?, ?, ?, '9933024', 'Cohésio 1', ?, ?, ?, 0, '{}')""", (f"2026-12-22T{h}", lib, code, q, deb, fin))
    conn.execute("""INSERT INTO devis (id, filename, client, qte_etiquettes, metrage_production_ml, imported_at)
                    VALUES (903, 'y.xlsx', 'TEMPOLOG', 600000, 17145, '2026-11-27')""")
    conn.execute("INSERT INTO rent_links (planning_entry_id, devis_id, updated_at) VALUES (796, 903, '2026-12-22')")
    devis_chiffrage.enregistrer(conn, 903, {"valeurs": {**valeurs, "prix_vente": 9922.36, "cout_matiere": 4682.74, "marge_brute": 4571.14},
                                            "sources": {}, "erreurs": []})
    conn.commit()
    partiel = fiche_rentabilite(conn, 796)
    e.execute("UPDATE vte_ligne SET qte=600000, htn=10218 WHERE livno=9933024")
    e.execute("UPDATE cde_ligne SET lpos=2 WHERE numero=9933024")
    e.commit()
    solde = fiche_rentabilite(conn, 796)
m = lambda f, k: f["reel"][k]["probable"]
check("provisoire, solde attendu", "solde de la facture" in partiel["manque"] and partiel["etat"] != "complet", partiel["manque"])
check("message chiffré", any("facturée à 43 % : 256 500 ex facturés sur 600 000" in a["message"].replace("\u202f", " ").replace("\xa0", " ")
                             for a in partiel["alertes"]), partiel["alertes"])
check("marge positive, la même qu'une fois tout facturé", m(partiel, "mb_pct") > 0
      and abs(m(partiel, "mb_pct") - m(solde, "mb_pct")) < 0.2, (m(partiel, "mb_pct"), m(solde, "mb_pct")))
check("marge par heure aussi", abs(m(partiel, "cout_horaire") - m(solde, "cout_horaire")) < 3,
      (m(partiel, "cout_horaire"), m(solde, "cout_horaire")))
check("soldé : plus rien n'est attendu", "solde de la facture" not in solde["manque"], solde["manque"])

print("6. Commandes regroupées dans une référence")
from app.services.rentabilite_reel import racines_commande  # noqa: E402
rac = lambda t, plages=False: [int(x) - 9900000 for x in racines_commande({"numero_of": t, "reference": t}, [], plages)]
for t, attendu in (("9932610+611+612+613", [32610, 32611, 32612, 32613]), ("9932913, 914, 915 et 916", [32913, 32914, 32915, 32916]),
                   ("9932449+ 652", [32449, 32652]), ("9932858, 860 & 861", [32858, 32860, 32861]),
                   ("9931685+86+87 +745/46", [31685, 31686, 31687, 31745, 31746]), ("9932756 +9932758", [32756, 32758]),
                   ("9931848 - 849 - L1", [31848, 31849]), ("9932980 - L12", [32980]), ("9932162 (marché 749)", [32162]),
                   ("9932982 + Marché 781", [32982]), ("9932494 + Stock", [32494]), ("9932339 - 08/07/2026", [32339]),
                   ("9932339 + 10 cartons", [32339]), ("Reliquat M.736 + solde M.719", [])):
    check(repr(t), rac(t) == attendu, rac(t))
check("plage : bornes seules par défaut", rac("9931835 à 837") == [31835, 31837])
check("plage développée sur demande", rac("9931835 à 837", True) == [31835, 31836, 31837], rac("9931835 à 837", True))


def commande(numero, code1, code2, qte, prix, lpos=2, facture=None):
    e.execute("INSERT INTO cde_entete VALUES (?, 0, '2026-11-01')", (numero,))
    e.execute("INSERT INTO cde_ligne VALUES (?, 0, 1, ?, ?, ?, ?, '11', 'x', ?)", (numero, code1, code2, qte, prix, lpos))
    if facture:
        e.execute("INSERT INTO vte_entete VALUES (?, 0, '2026-12-10')", (numero,))
        e.execute("INSERT INTO vte_ligne VALUES (?, 0, ?, 1, 1, ?, ?, 'x', ?, ?, ?, '11')",
                  (numero, numero, code1, code2, facture, prix, round(facture * prix / 1000, 2)))
    e.commit()


def dossier(conn, pid, ref, art, qte, ml, devis_id=903):
    conn.execute("""INSERT INTO planning_entries (id, machine_id, position, reference, client, statut, numero_of, ref_produit, laize)
                    VALUES (?, 1, ?, ?, 'X', 'termine', ?, ?, 470)""", (pid, pid, ref, ref, art))
    for h, code, lib, q, deb, fin in (("08:00:00", "01", "01 - Démarrer un dossier", 0, 0, None),
                                      ("08:10:00", "03", "03 - Production", 0, None, None),
                                      ("16:00:00", "89", "89 - Fin de production", qte, None, ml)):
        conn.execute("""INSERT INTO production_data (operateur, date_operation, operation, operation_code, no_dossier, machine,
                            quantite_traitee, metrage_total_debut, metrage_total_fin, fin_dossier, data)
                        VALUES ('A', ?, ?, ?, ?, 'Cohésio 1', ?, ?, ?, 0, '{}')""", (f"2026-12-05T{h}", lib, code, ref, q, deb, fin))
    conn.execute("INSERT INTO rent_links (planning_entry_id, devis_id, updated_at) VALUES (?, ?, '2026-12-05')", (pid, devis_id))
    conn.commit()


for n, q in ((9932610, 200000), (9932611, 200000), (9932612, 200000)):
    commande(n, "965", "0001", q, 17.0, facture=q)
commande(9932613, "777", "0001", 50000, 99.0, facture=50000)          # autre article
with get_db() as conn:
    dossier(conn, 598, "9932610+611+612+613", "965/0001", 600000, 17145)
    f = fiche_rentabilite(conn, 598)
    check("les trois factures de l'article, pas la quatrième", f["reel"]["prix_vente"] == 10200.0
          and f["racines"] == ["9932610", "9932611", "9932612"], (f["reel"]["prix_vente"], f["racines"]))
    e.execute("DELETE FROM vte_ligne WHERE livno=9932612"); e.execute("UPDATE cde_ligne SET lpos=0 WHERE numero=9932612"); e.commit()
    p = fiche_rentabilite(conn, 598)
    check("une commande sans facture : provisoire, même marge", "facture de la commande 9932612" in p["manque"]
          and abs(m(p, "mb_pct") - m(f, "mb_pct")) < 0.2, (p["manque"], m(p, "mb_pct"), m(f, "mb_pct")))
    # « 9931675+996 » cite la commande Evergreen sans nommer de ligne.
    dossier(conn, 93, "9931675+996", "470/0011", 1500000, 12000, 286)
    ev = fiche_rentabilite(conn, 292)
    check("un regroupement ne prend rien à qui nomme ses lignes", ev["reel"]["prix_vente"] == 11332.64, ev["reel"]["prix_vente"])

    print("7. Production « + Stock »")
    commande(9932869, "690", "0034", 100000, 17.0, facture=100000)
    dossier(conn, 721, "9932869 + Stock", "690/0034", 600000, 17145)
    s = fiche_rentabilite(conn, 721)
    check("le stock est compté au prix de la commande", s["reel"]["prix_vente"] == 10200.0
          and s["prix_estime"]["surplus"] == 500000, (s["reel"]["prix_vente"], s["prix_estime"]))
    check("la fiche le dit", any("produits pour le stock" in a["message"] for a in s["alertes"])
          and not any("gâche" in a["message"] for a in s["alertes"]), s["alertes"])
    commande(9932870, "690", "0035", 100000, 17.0, facture=100000)
    dossier(conn, 722, "9932870", "690/0035", 600000, 17145)
    g = fiche_rentabilite(conn, 722)
    check("sans la mention Stock : l'excédent reste de la gâche", g["reel"]["prix_vente"] == 1700.0 and not g["prix_estime"], g["reel"]["prix_vente"])
    commande(9932871, "690", "0036", 200000, 17.0, lpos=1, facture=100000)
    dossier(conn, 723, "9932871 + Stock", "690/0036", 600000, 17145)
    h = fiche_rentabilite(conn, 723)
    check("stock et facture partielle ensemble : même marge", "solde de la facture" in h["manque"]
          and abs(m(h, "mb_pct") - m(s, "mb_pct")) < 0.2 and h["reel"]["prix_vente"] == 8500.0, (m(h, "mb_pct"), m(s, "mb_pct"), h["reel"]["prix_vente"]))

print("8. Quantité et compteur se contredisent : l'OF tranche")
S = [{"dossier": "x", "date": "2026-12-21", "qte": 132500, "ml": 3932}, {"dossier": "x", "date": "2026-12-22", "qte": 9450000, "ml": 5059}]
r = F.arbitrer_impossible(S, 48.8, 9582500, 452000)
check("Stock 1153/0029 : la fin fautive est estimée au compteur", r["qte"] == 379500 and not r["compteur_faux"]
      and [x["date"] for x in r["estimees"]] == ["2026-12-22"], r)
r = F.arbitrer_impossible([{"date": "d", "qte": 256000, "ml": 58}], 28.6, 256000, 256000)
check("9932713 : le compteur est faux, la quantité reste", r["qte"] == 256000 and r["compteur_faux"] and not r["estimees"], r)
r = F.arbitrer_impossible(S, 48.8, 9582500, 0)
check("sans OF, on ne tranche pas", r["qte"] == 9582500 and not r["compteur_faux"] and not r["estimees"], r)
with get_db() as conn:
    conn.execute("UPDATE production_data SET quantite_traitee=60000000 WHERE no_dossier='9932870' AND operation_code='89'")
    conn.commit()
    import app.services.rentabilite_reel as RR
    vrai = RR._quantite_of
    RR._quantite_of = lambda c, i: 600000.0 if i == 722 else vrai(c, i)
    try:
        f = fiche_rentabilite(conn, 722)
    finally:
        RR._quantite_of = vrai
    p = f["production"]
    check("la fiche ne calcule plus avec la quantité impossible", p["retenue"] < 1000000
          and any("Quantité saisie impossible le" in x for x in f["raisons"]) and f["etat"] != "complet", (p["retenue"], f["raisons"]))
    check("récap : opérateur, temps et passage signalé", len(p["passages"]) == 1 and p["passages"][0]["operateur"] == "A"
          and p["passages"][0]["duree_mn"] == 480.0 and p["passages"][0]["estime"], p["passages"])

print("9. Le devis affiché est celui de la quantité du dossier")
with get_db() as conn:
    dossier(conn, 724, "9932610 - L1", "965/0001", 60000, 1715)
    f = fiche_rentabilite(conn, 724)
    dev = [x for x in f["cascade_cout_horaire"] if x["nature"] == "total"][0]["valeur"]
    check("jauge et cascade partent du même devis", f["ramene"] != 1.0
          and abs(f["devis_calcul"]["cout_horaire"] - dev) < 1, (f["ramene"], f["devis_calcul"]["cout_horaire"], dev))

with get_db() as conn:
    conn.execute("""INSERT INTO production_data (operateur, date_operation, operation, operation_code, no_dossier, machine, commentaire, data)
                    VALUES ('A', '2026-12-05T10:00:00', '64 - Intervention technique', '64', '9932610 - L1', 'Cohésio 1', 'changement de lame', '{}')""")
    conn.commit()
    a = fiche_rentabilite(conn, 724)["production"]["arrets"]
    check("une intervention technique est une cause d'arrêt, avec son commentaire", len(a) == 1
          and a[0]["libelle"] == "Intervention technique" and a[0]["minutes"] == 360 and a[0]["commentaires"] == ["changement de lame"], a)

print("10. Devis contre réel : chaque ligne, son effet, et le bilan")
with get_db() as conn:
    for pid in (796, 292, 598, 721, 723, 724):
        f = fiche_rentabilite(conn, pid)
        for g in f["comparaison"]["groupes"]:
            somme = sum(l["effet"] or 0 for l in g["lignes"])
            check(f"{pid} {g['cle']} : les effets font l'écart", abs(somme - g["total"]["effet"]) <= 2.5, (somme, g["total"]))
    f = fiche_rentabilite(conn, 723)
    g = f["comparaison"]["groupes"][0]
    pv = g["lignes"][0]
    check("facture partielle : comparée comme si tout était facturé", pv["reel"] > f["reel"]["prix_vente"] and "Facturé à" in pv["note"], pv)
    b = f["comparaison"]["bilan"]
    check("bilan : la première cause va dans le sens de l'écart", not b["causes"] or b["causes"][0]["effet"] * b["ecart"] > 0, b)

from app.services.rentabilite_comparaison import quantite_eloignee
check("devis de 72 000 ex pour 1,2 million : éloigné", quantite_eloignee(72000, 1200000) == {"devis": 72000, "produit": 1200000})
check("devis de 4 millions pour 200 000 : éloigné", quantite_eloignee(4000000, 200000) is not None)
check("du simple au double : comparable", quantite_eloignee(100000, 200000) is None)
check("quantité inconnue : pas de signalement", quantite_eloignee(0, 200000) is None)

print("11. Prix du devis contre prix vendu, production au-delà de la commande")
from app.services import rentabilite_prix as RP
check("SNV : 5,29 facturé, 9,92 au devis", RP.comparer([9.92], 5.29) == {"devis": 9.92, "ecart_pct": -46.7})
check("le palier le plus proche est comparé", RP.comparer([18.83, 15.07], 15.07)["ecart_pct"] == 0)
check("sans prix, rien à dire", RP.comparer([], 5.0) is None and RP.comparer([5.0], 0) is None)
v = RP.prix_vendu(None, [], {"qte_ex": 1000, "lignes": [{"cuv": "11", "htn": 5.0}, {"cuv": "26", "htn": 300.0}]})
check("un forfait (outil, cliché) n'entre pas dans le prix au mille", v == {"prix": 5.0, "source": "facturé"}, v)
check("la facture passe avant la commande", RP.prix_vendu(None, [], None, None, {"prix": [4.0]}) == {"prix": 4.0, "source": "commandé"})
check("deux prix de commande : on ne choisit pas", RP.prix_vendu(None, [], None, None, {"prix": [4.0, 6.0]}) is None)
check("PROSOL : trois articles, un numéro de dossier",
      abs(F.part_des_saisies({"a": 522000, "b": 348000, "c": 348000}, "a", 1222800) - 0.4286) < 0.001)
check("la production d'un seul OF ne se partage pas", F.part_des_saisies({"a": 126000, "b": 126000}, "a", 126000) == 1.0)
check("OF manquant : pas de partage", F.part_des_saisies({"a": 126000, "b": 0}, "a", 250000) == 1.0)
check("SODEBO : l'OF demandait le double", F.surplus_prevu(8448000, 4224000, 8448000) == 4224000)
check("surproduction que l'OF n'explique pas", F.surplus_prevu(302400, 90000, 91800) == 0)
check("tolérance d'impression", F.surplus_prevu(102000, 100000, 105000) == 0)
SS = [{"dossier": "x", "date": "d", "qte": 2520002, "ml": 4515}, {"dossier": "x", "date": "e", "qte": 963000, "ml": 15810}]
check("fin de production impossible repérée une par une", F.session_aberrante(SS, 52.5) and not F.session_aberrante(SS[1:], 52.5))

print("12. Trop peu d'étiquettes pour les mètres")
TF = [{"dossier": "x", "date": "2026-12-22", "qte": 0.0, "ml": 0.0}, {"dossier": "x", "date": "2026-12-22", "qte": 1.8, "ml": 21100.0},
      {"dossier": "x", "date": "2026-12-23", "qte": 1110000.0, "ml": 12456.0}]
r = F.quantites_trop_faibles(TF, 81.65, 1110001.8, 2905000)
check("Marché 798 - L2 : 1,8 lu en millions", r["qte"] == 2910000 and r["estimees"][0]["unite"] == "millions", r)
check("même sans OF", F.quantites_trop_faibles(TF, 81.65, 1110001.8, 0)["qte"] == 2910000)
T2 = [{"dossier": "x", "date": "d", "qte": 10000.0, "ml": 8956.0}]
r = F.quantites_trop_faibles(T2, 13.18, 10000, 118000)
check("estimée au compteur quand l'OF le confirme", r["qte"] == 118000 and "unite" not in r["estimees"][0], r)
r = F.quantites_trop_faibles(T2, 13.18, 10000, 0)
check("sans OF : signalée, pas corrigée", r["qte"] == 10000 and r["trop_faible"] and not r["estimees"], r)
r = F.quantites_trop_faibles(T2, 13.18, 10000, 10000)
check("l'OF demandait bien 10 000 : rien", r == {"qte": 10000, "estimees": [], "trop_faible": False}, r)
r = F.quantites_trop_faibles([{"dossier": "x", "date": "d", "qte": 0, "ml": 9000.0}, {"dossier": "x", "date": "e", "qte": 240000.0, "ml": 9000.0}], 13.0, 240000, 0)
check("saisie à zéro reprise par le poste suivant : rien", r["qte"] == 240000 and not r["trop_faible"], r)

print("13. Un passage à moitié rendement")
P = lambda *l: [{"dossier": "x", "date": f"2026-12-{23 + i}", "qte": q, "ml": m} for i, (q, m) in enumerate(l)]
EB = P((331200.0, 6093.0), (2028600.0, 40736.0), (838350.0, 33400.0))
r = F.passages_en_retrait(EB, 3198150, 4015800)
check("EBLY Marché 778 : le dernier passage seul", [(e["date"], e["au_metre"]) for e in r] == [("2026-12-25", 25.1)], r)
check("saisie corrigée : plus rien", F.passages_en_retrait(P((331200, 6093), (2028600, 40736), (1676700, 33400)), 4036500, 4015800) == [])
check("sans OF : rien", F.passages_en_retrait(EB, 3198150, 0) == [])
check("total déjà à l'OF : rien", F.passages_en_retrait(EB, 3198150, 3200000) == [])
check("un seul passage : rien à comparer", F.passages_en_retrait(P((838350, 33400)), 838350, 1676700) == [])
check("poste suivant qui reprend tout : rien", F.passages_en_retrait(P((100000, 10000), (900000, 10000)), 1000000, 1000000) == [])
check("manque négligeable : rien", F.passages_en_retrait(P((2000000, 40000), (10000, 1000)), 2010000, 2100000) == [])
check("référence plausible au devis : toujours signalé", len(F.passages_en_retrait(EB, 3198150, 4015800, 49.7)) == 1)
M783 = P((0.0, 5237.0), (268000.0, 21241.0), (330000.0, 6547.0))
check("Marché 783 : c'est l'autre passage qui est impossible", F.passages_en_retrait(M783, 598000, 800000, 13.1) == [])
check("combler n'approche pas l'OF : rien", F.passages_en_retrait(EB, 3198150, 3300000) == [])

print("14. Trop d'étiquettes pour les mètres")
r = F.quantite_en_exces(M783, 598000, 13.1)
check("Marché 783 : 18 au mètre pour 13 prévus", r == {"ml": 33025.0, "au_metre": 18.1, "prevu_au_metre": 13.1}, r)
check("ramené au compteur : plus rien", F.quantite_en_exces(M783, 433000, 13.1) is None)
check("poste qui reprend la quantité du précédent : rien", F.quantite_en_exces(P((0, 10000), (300000, 5000)), 300000, 20.0) is None)
check("sans devis : rien à comparer", F.quantite_en_exces(M783, 598000, 0) is None)
check("compteur absent : on ne juge pas", F.quantite_en_exces(P((300000, None), (300000, 5000)), 600000, 20.0) is None)
check("trop peu de mètres : on ne juge pas", F.quantite_en_exces(P((60000, 1500)), 60000, 20.0) is None)

print("\nTOUT OK" if not FAIL else f"\n{len(FAIL)} ECHEC(S) : {FAIL}")
sys.exit(1 if FAIL else 0)
