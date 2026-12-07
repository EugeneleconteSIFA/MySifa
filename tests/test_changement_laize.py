"""
Changement de laize en cours de dossier (formulaire « changement_laize »).

- migration `prod_changements_laize` rejouable, seed du code 96 ;
- tronçons mesurés au compteur : 01 → 96 → 89, plusieurs 96, reprise sur la
  dernière laize, machine sans 96 ignorée, saisie annulée ignorée ;
- lignes de déstockage découpées au prorata, total conservé ;
- compteur manquant : ligne gardée entière, non sortie automatiquement.

Lancer : python3 tests/test_changement_laize.py
"""
import importlib.util
import sqlite3
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

import database  # noqa: E402,F401  — d'abord, toujours (CLAUDE.md)
from app.services import changement_laize as cl  # noqa: E402

FAIL = []


def check(label, got, expected):
    ok = got == expected
    print(("ok   " if ok else "KO   ") + label.ljust(64) + ("" if ok else f"{got!r}   attendu {expected!r}"))
    if not ok:
        FAIL.append(label)


def base():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE operation_codes (code TEXT PRIMARY KEY, label TEXT, formulaire TEXT)""")
    conn.executemany("INSERT INTO operation_codes VALUES (?,?,?)",
                     [("96", "Changement de laize", None), ("93", "Maintenance", "maintenance")])
    conn.execute("""CREATE TABLE production_data (
        id INTEGER PRIMARY KEY, date_operation TEXT, operation_code TEXT, machine TEXT,
        no_dossier TEXT, metrage_total_debut REAL, metrage_prevu REAL,
        metrage_total_fin REAL, metrage_reel REAL, metrage_compteur REAL,
        est_annule INTEGER DEFAULT 0)""")
    spec = importlib.util.spec_from_file_location(
        "m", RACINE / "app/core/migrations/2026_12_07_changement_laize.py")
    mig = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mig)
    mig.appliquer(conn)
    mig.appliquer(conn)  # rejouable
    return conn


def saisie(conn, id_, date, code, machine="M1", debut=None, fin=None, ctr=None, annule=0, dossier="D1"):
    conn.execute(
        """INSERT INTO production_data (id, date_operation, operation_code, machine, no_dossier,
               metrage_total_debut, metrage_total_fin, metrage_compteur, est_annule)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (id_, date, code, machine, dossier, debut, fin, ctr, annule))


def chgt(conn, saisie_id, matiere_id, laize_id):
    conn.execute("INSERT INTO prod_changements_laize (saisie_id, matiere_id, laize_id) VALUES (?,?,?)",
                 (saisie_id, matiere_id, laize_id))


# ── Migration ────────────────────────────────────────────────────────────
conn = base()
check("seed : 96 ouvre le formulaire changement_laize", cl.codes_formulaire(conn), {"96"})
conn.execute("UPDATE operation_codes SET formulaire='maintenance' WHERE code='96'")
spec = importlib.util.spec_from_file_location("m2", RACINE / "app/core/migrations/2026_12_07_changement_laize.py")
mig = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mig)
mig.appliquer(conn)
check("réglage fait dans Paramètres conservé", cl.codes_formulaire(conn), set())

# ── Un changement : 01 à 1 000, 96 à 4 000, 89 à 10 000 ─────────────────
conn = base()
saisie(conn, 1, "2026-12-07T08:00:00", "01", debut=1000)
saisie(conn, 2, "2026-12-07T09:00:00", "96", ctr=4000)
saisie(conn, 3, "2026-12-07T12:00:00", "89", fin=10000)
chgt(conn, 2, 10, 250)
t = cl.troncons(conn, "D1")
check("un changement : 3 000 m au départ, 6 000 m sur la 250",
      t["matieres"][10], {None: 3000.0, 250: 6000.0})
check("un changement : complet", t["incomplet"], False)
check("état avant la 89 : matière 10 sur la 250", cl.etat_avant(conn, "D1", 3), {10: 250})
check("état avant la 96 : laize de départ", cl.etat_avant(conn, "D1", 2), {})

lignes = [
    {"kind": "support", "matiere_id": 10, "laizee": True, "laize_id": 330, "besoin": 9000.0,
     "quantite": 1.8, "destockable": True, "manque": [],
     "laizes": [{"laize_id": 330, "valeur_mm": 330, "stock": 12}, {"laize_id": 250, "valeur_mm": 250, "stock": 4}]},
    {"kind": "glassine", "matiere_id": 11, "laizee": True, "laize_id": 330, "besoin": 9000.0,
     "quantite": 1.0, "destockable": True, "manque": [], "laizes": []},
    {"kind": "carton", "matiere_id": 12, "laizee": False, "laize_id": None, "quantite": 0.2,
     "destockable": True, "manque": []},
]
out = cl.repartir_lignes(conn, "D1", lignes)
sup = [l for l in out if l["matiere_id"] == 10]
check("support découpé en deux lignes", sorted(l["laize_id"] for l in sup), [250, 330])
check("quantité sur la 250 = 2/3", next(l["quantite"] for l in sup if l["laize_id"] == 250), 1.2)
check("quantité sur la 330 = 1/3", next(l["quantite"] for l in sup if l["laize_id"] == 330), 0.6)
check("total conservé", round(sum(l["quantite"] for l in sup), 6), 1.8)
check("stock affiché celui de la laize", next(l["stock_actuel"] for l in sup if l["laize_id"] == 250), 4.0)
check("lignes découpées destockables", all(l["destockable"] for l in sup), True)
check("matière non cochée intacte", [l for l in out if l["matiere_id"] == 11], [lignes[1]])
check("carton intact", [l for l in out if l["matiere_id"] == 12], [lignes[2]])

# ── Deux changements, reprise sur la dernière laize, autre machine ignorée ──
conn = base()
saisie(conn, 1, "2026-12-07T08:00:00", "01", debut=0)
saisie(conn, 2, "2026-12-07T09:00:00", "96", ctr=1000)
saisie(conn, 3, "2026-12-07T10:00:00", "89", fin=3000)
saisie(conn, 4, "2026-12-08T08:00:00", "01", debut=5000)
saisie(conn, 5, "2026-12-08T09:00:00", "96", ctr=6000)
saisie(conn, 6, "2026-12-08T10:00:00", "89", fin=6500)
saisie(conn, 7, "2026-12-09T08:00:00", "01", machine="REPIQ", debut=0)
saisie(conn, 8, "2026-12-09T09:00:00", "89", machine="REPIQ", fin=99999)
chgt(conn, 2, 10, 250)
chgt(conn, 5, 10, 330)
t = cl.troncons(conn, "D1")
check("deux 96 + reprise : 1 000 / 3 000 / 500",
      t["matieres"][10], {None: 1000.0, 250: 3000.0, 330: 500.0})

# Retour sur la laize de départ : regroupé avec le premier tronçon.
out = cl.repartir_lignes(conn, "D1", [
    {"kind": "support", "matiere_id": 10, "laizee": True, "laize_id": 330, "quantite": 4.5,
     "destockable": True, "manque": [], "laizes": []}])
check("retour à la laize de départ regroupé",
      {l["laize_id"]: l["quantite"] for l in out}, {330: 1.5, 250: 3.0})

# ── Saisie annulée ───────────────────────────────────────────────────────
conn.execute("UPDATE production_data SET est_annule=1 WHERE id=5")
check("96 annulée ignorée", cl.troncons(conn, "D1")["matieres"][10], {None: 1000.0, 250: 3500.0})

# ── Compteur manquant ────────────────────────────────────────────────────
conn = base()
saisie(conn, 1, "2026-12-07T08:00:00", "01", debut=None)
saisie(conn, 2, "2026-12-07T09:00:00", "96", ctr=4000)
saisie(conn, 3, "2026-12-07T12:00:00", "89", fin=10000)
chgt(conn, 2, 10, 250)
li = {"kind": "support", "matiere_id": 10, "laizee": True, "laize_id": 330, "quantite": 1.8,
      "destockable": True, "manque": [], "laizes": []}
out = cl.repartir_lignes(conn, "D1", [li])
check("compteur manquant : ligne entière", len(out), 1)
check("compteur manquant : pas de sortie automatique", out[0]["destockable"], False)

# ── Sans changement : rien ne bouge ──────────────────────────────────────
conn = base()
saisie(conn, 1, "2026-12-07T08:00:00", "01", debut=0)
check("sans changement : lignes rendues telles quelles", cl.repartir_lignes(conn, "D1", [li]), [li])

print()
if FAIL:
    print(f"{len(FAIL)} échec(s)")
    sys.exit(1)
print("tout est vert")
