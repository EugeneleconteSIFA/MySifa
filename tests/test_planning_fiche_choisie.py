"""
Planning : la fiche technique choisie à la main sur un dossier.

Demande d'Eugène (07/12/2026) : choisir ou créer la fiche d'un dossier depuis
le Planning, et que ce choix vaille PARTOUT. Ce que le test verrouille :
- sans choix, la règle automatique (`choisir_fiche`) ne change pas ;
- un choix passe avant la règle, même vers la fiche d'une autre référence ;
- une fiche choisie puis supprimée rend la main à la règle ;
- Besoins matières (`attacher_fiches`) calcule sur la fiche choisie, que
  l'appelant ait sélectionné la colonne ou non ;
- la migration est rejouable.

Lancer : python3 tests/test_planning_fiche_choisie.py
"""

import os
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
from app.routers import besoins_matieres as bm  # noqa: E402
from app.services.fiche_choix import choisir_fiche, fiche_forcee  # noqa: E402
import importlib  # noqa: E402
mig = importlib.import_module("app.core.migrations.2026_12_07_planning_fiche_choisie")

FAIL = []


def check(label, got, expected):
    ok = got == expected
    print(("ok   " if ok else "KO   ") + label.ljust(64) + f"{got!r}"
          + ("" if ok else f"   attendu {expected!r}"))
    if not ok:
        FAIL.append(label)


with get_db() as conn:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(planning_entries)")}
    check("colonne fiche_technique_id créée par la migration", "fiche_technique_id" in cols, True)

    r = conn.execute("SELECT id FROM machines WHERE nom='Cohésio 1'").fetchone()
    mid = r[0] if r else conn.execute(
        "INSERT INTO machines (nom, code) VALUES ('Cohésio 1', 'TST1')").lastrowid

    def fiche(ref, norm, machine, support):
        cur = conn.execute(
            "INSERT INTO fiches_techniques (reference, ref_produit_norm, machine, support, date_import) "
            "VALUES (?, ?, ?, ?, '2026-12-01T08:00:00')", (ref, norm, machine, support))
        return cur.lastrowid

    f_auto = fiche("9001/0001 - COHESIO 1", "9001/0001", "COHESIO 1", "THERMIQUE AUTO")
    f_main = fiche("9002/0002 - COHESIO 1", "9002/0002", "COHESIO 1", "VELIN MAIN")
    f_jetee = fiche("9003/0003", "9003/0003", "", "COUCHE")

    cur = conn.execute(
        "INSERT INTO planning_entries (machine_id, reference, ref_produit, ref_produit_norm, statut, position) "
        "VALUES (?, 'DOS-1', '9001/0001', '9001/0001', 'attente', 1)", (mid,))
    pe = cur.lastrowid
    conn.commit()

    auto = choisir_fiche(conn, "9001/0001", "Cohésio 1", None, colonnes="id", dossier_id=pe)
    check("sans choix : règle automatique", auto and auto["id"], f_auto)
    check("sans choix : fiche_forcee vaut None", fiche_forcee(conn, pe), None)

    conn.execute("UPDATE planning_entries SET fiche_technique_id=? WHERE id=?", (f_main, pe))
    conn.commit()
    forcee = choisir_fiche(conn, "9001/0001", "Cohésio 1", None, colonnes="id, support", dossier_id=pe)
    check("choix à la main : passe avant la règle", forcee and forcee["id"], f_main)
    check("choix à la main : colonnes demandées", forcee and forcee["support"], "VELIN MAIN")
    sans_dossier = choisir_fiche(conn, "9001/0001", "Cohésio 1", None, colonnes="id")
    check("sans dossier_id : règle automatique inchangée", sans_dossier and sans_dossier["id"], f_auto)
    sans_ref = choisir_fiche(conn, None, None, None, colonnes="id", dossier_id=pe)
    check("choix à la main sans référence", sans_ref and sans_ref["id"], f_main)

    pes = [dict(r) for r in conn.execute(bm._SQL_PE).fetchall()]
    bm.attacher_fiches(conn, pes)
    d = [p for p in pes if p["id"] == pe][0]
    check("Besoins matières : fiche choisie", d["ft_id"], f_main)
    check("Besoins matières : ses champs", d["ft_support"], "VELIN MAIN")

    conn.execute("UPDATE planning_entries SET fiche_technique_id=? WHERE id=?", (f_jetee, pe))
    conn.execute("DELETE FROM fiches_techniques WHERE id=?", (f_jetee,))
    conn.commit()
    check("fiche choisie supprimée : fiche_forcee vaut None", fiche_forcee(conn, pe), None)
    repli = choisir_fiche(conn, "9001/0001", "Cohésio 1", None, colonnes="id", dossier_id=pe)
    check("fiche choisie supprimée : retour à la règle", repli and repli["id"], f_auto)
    pes = [dict(r) for r in conn.execute(bm._SQL_PE).fetchall()]
    bm.attacher_fiches(conn, pes)
    check("Besoins matières : retour à la règle", [p for p in pes if p["id"] == pe][0]["ft_id"], f_auto)

    mig.appliquer(conn)
    mig.appliquer(conn)
    check("migration rejouable", True, True)

if FAIL:
    print(f"\n{len(FAIL)} échec(s).")
    sys.exit(1)
print("\nTous les cas passent.")
