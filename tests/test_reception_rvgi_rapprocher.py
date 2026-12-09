"""
Réception RVGI : ce que l'ERP défait après l'intégration revient dans MyStock.

Cas réels de l'inventaire du 08/12/2026 : la ligne 29052 (glassine 470,
325 170 m) supprimée puis ressaisie dans RVGI restait en stock, et 6081/1,
baissée de 289 180 à 270 980 m dans l'ERP, n'avait jamais suivi.

Vérifie aussi les deux garde-fous : un miroir à moitié vide ne retire rien,
une vague de suppressions est suspendue.
"""
import sqlite3
import sys

sys.path.insert(0, ".")
from app.services import reception_rvgi as rr                # noqa: E402

ko = 0


def check(libelle, obtenu, attendu):
    global ko
    ok = obtenu == attendu
    if not ok:
        ko += 1
    print(("ok   " if ok else "KO   ") + libelle + ("" if ok else f" : {obtenu!r} au lieu de {attendu!r}"))


def bases(lignes_erp, integrees):
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
        CREATE TABLE erp_reception_integree (lif_id INTEGER PRIMARY KEY, numero, ligne, amjl,
            qte_rvgi REAL, matiere_id INTEGER, laize_id INTEGER, quantite REAL, unite, regime,
            mouvement_id INTEGER, reception_id INTEGER, integre_at, integre_par);
        CREATE TABLE erp_reception_annulee (id INTEGER PRIMARY KEY, lif_id, matiere_id, laize_id,
            quantite, unite, regime, integre_at, integre_par, mouvement_id, annule_at, annule_par);
        CREATE TABLE stock_receptions (id INTEGER PRIMARY KEY, nb_bobines INTEGER DEFAULT 0,
            rvgi_qte_attendue REAL);
        CREATE TABLE stock_reception_items (id INTEGER PRIMARY KEY, reception_id INTEGER);
    """)
    for lif, qte, q, rid in integrees:
        c.execute("INSERT INTO erp_reception_integree (lif_id, numero, ligne, amjl, qte_rvgi, "
                  "matiere_id, laize_id, quantite, unite, regime, mouvement_id, reception_id) "
                  "VALUES (?,?,1,'2026-10-09',?,53,3,?,'bobine','attente',?,?)",
                  (lif, lif, qte, q, lif * 10, rid))
        if rid:
            c.execute("INSERT INTO stock_receptions (id, nb_bobines, rvgi_qte_attendue) "
                      "VALUES (?,0,?)", (rid, q))
    e = sqlite3.connect(":memory:")
    e.row_factory = sqlite3.Row
    e.execute("CREATE TABLE lif_ligne (id INTEGER PRIMARY KEY, qte TEXT, corbeille INTEGER)")
    for lif, qte, corb in lignes_erp:
        e.execute("INSERT INTO lif_ligne VALUES (?,?,?)", (lif, qte, corb))
    return c, e


mouvements = []


def mvt(conn, user, matiere_id, type_mvt, quantite, **kw):
    mouvements.append((matiere_id, type_mvt, round(quantite, 4), kw.get("laize_id"),
                       kw.get("annule_mouvement_id")))
    return {"mouvement_id": len(mouvements)}


SYNCHRO = {"id": None, "nom": "Synchro RVGI"}

# 1. Une ligne supprimée, une modifiée, une intacte.
# Quatre lignes intactes de plus : le miroir doit porter l'essentiel de
# l'historique pour que le rapprochement s'autorise à retirer.
intactes = [(29900 + k, 120000, 10.0, None) for k in range(4)]
integrees = [(29052, 325170, 18.065, 37), (29782, 289180, 16.0656, 72)] + intactes
c, e = bases([(29782, "270980", 0)] + [(l, "120000", 0) for l, *_ in intactes], integrees)
mouvements.clear()
b = rr.rapprocher(c, e, SYNCHRO, mvt)
check("ligne supprimée retirée", [r["lif_id"] for r in b["retirees"]], [29052])
check("sortie qui pointe l'entrée", mouvements[0], (53, "sortie", 18.065, 3, 290520))
check("ligne supprimée sortie de l'historique",
      c.execute("SELECT COUNT(*) FROM erp_reception_integree WHERE lif_id=29052").fetchone()[0], 0)
check("annulation tracée",
      c.execute("SELECT COUNT(*) FROM erp_reception_annulee WHERE lif_id=29052").fetchone()[0], 1)
check("réception vide supprimée",
      c.execute("SELECT COUNT(*) FROM stock_receptions WHERE id=37").fetchone()[0], 0)
check("quantité corrigée : sortie de la différence", mouvements[1], (53, "sortie", 1.0111, 3, None))
check("historique à la nouvelle quantité",
      tuple(c.execute("SELECT qte_rvgi, quantite FROM erp_reception_integree WHERE lif_id=29782").fetchone()),
      (270980.0, 15.0545))
check("quantité attendue suivie",
      c.execute("SELECT rvgi_qte_attendue FROM stock_receptions WHERE id=72").fetchone()[0], 15.0545)
check("ligne intacte : rien", len(mouvements), 2)

# 2. Rejouer ne refait rien.
mouvements.clear()
b = rr.rapprocher(c, e, SYNCHRO, mvt)
check("second passage sans effet", (len(mouvements), b["retirees"], b["modifiees"]), (0, [], []))

# 3. Corbeille = supprimée ; bobines scannées = à vérifier, rien ne bouge.
c, e = bases([(1, "100", 1), (2, "100", 1), (3, "100", 0)],
             [(1, 100, 1.0, None), (2, 100, 1.0, 5), (3, 100, 1.0, None)])
c.execute("INSERT INTO stock_reception_items (reception_id) VALUES (5)")
mouvements.clear()
b = rr.rapprocher(c, e, SYNCHRO, mvt, seuil_retraits=10)
check("corbeille retirée", [r["lif_id"] for r in b["retirees"]], [1])
check("bobines scannées : à vérifier", [a["lif_id"] for a in b["a_verifier"]], [2])
check("bobines scannées : réception gardée",
      c.execute("SELECT COUNT(*) FROM erp_reception_integree WHERE lif_id=2").fetchone()[0], 1)

# 4. Miroir incomplet : rien n'est touché.
c, e = bases([(1, "100", 0)], [(i, 100, 1.0, None) for i in range(1, 11)])
mouvements.clear()
b = rr.rapprocher(c, e, SYNCHRO, mvt)
check("miroir incomplet : suspendu", (bool(b["suspendu"]), len(mouvements)), (True, 0))

# 5. Vague de suppressions : suspendue et listée.
n = 40
c, e = bases([(i, "100", 0) for i in range(1, n - 4)], [(i, 100, 1.0, None) for i in range(1, n + 1)])
mouvements.clear()
b = rr.rapprocher(c, e, SYNCHRO, mvt, seuil_retraits=3)
check("vague : retraits suspendus", (len(b["retirees"]), len(mouvements)), (0, 0))
check("vague : listée à vérifier", len(b["a_verifier"]), 5)

print()
print("TOUT EST VERT" if not ko else f"{ko} ECHEC(S)")
sys.exit(1 if ko else 0)
