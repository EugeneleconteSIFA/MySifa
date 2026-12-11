"""
Planning : produit spécial (Test, Nouveau client…), table planning_typologies.

Demande d'Eugène (10/12/2026) : une typologie de dossier, « - » par défaut,
choisie dans la fiche du dossier. Ce que le test verrouille :
- la migration crée la table, la colonne et le référentiel, et se rejoue ;
- un dossier sans typologie reste à NULL (« - ») ;
- un id inconnu est refusé, une typologie désactivée reste lisible ;
- le champ n'est écrit que s'il est envoyé ;
- le journal nomme la typologie, pas son id ;
- une typologie portée par un dossier se désactive au lieu d'être supprimée.

Lancer : python3 tests/test_planning_typologies.py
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
from fastapi import HTTPException  # noqa: E402
from app.routers import planning as pl  # noqa: E402
from app.services import planning_typologies as pt  # noqa: E402
import importlib  # noqa: E402
mig = importlib.import_module("app.core.migrations.2026_12_10_planning_typologies")

FAIL = []


def check(label, got, expected):
    ok = got == expected
    print(("ok   " if ok else "KO   ") + label.ljust(64) + f"{got!r}"
          + ("" if ok else f"   attendu {expected!r}"))
    if not ok:
        FAIL.append(label)


with get_db() as conn:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(planning_entries)")}
    check("colonne typologie_id créée", "typologie_id" in cols, True)
    libelles = [t["libelle"] for t in pt.lister(conn)]
    check("référentiel seedé, dans l'ordre", libelles[:4], ["Test", "Nouveau client", "Nouveau produit", "Échantillon"])
    mig.appliquer(conn)
    check("migration rejouable sans doublon", len(pt.lister(conn)), len(libelles))

    r = conn.execute("SELECT id FROM machines LIMIT 1").fetchone()
    mid = r[0] if r else conn.execute("INSERT INTO machines (nom, code) VALUES ('M', 'TST')").lastrowid
    pe = conn.execute(
        "INSERT INTO planning_entries (machine_id, reference, statut, position) VALUES (?, 'DOS-1', 'attente', 1)",
        (mid,)).lastrowid
    conn.commit()
    lire = lambda: conn.execute("SELECT typologie_id FROM planning_entries WHERE id=?", (pe,)).fetchone()[0]
    check("dossier neuf : « - »", lire(), None)

    test_id = next(t["id"] for t in pt.lister(conn) if t["libelle"] == "Test")
    pl._poser_typologie(conn, pe, {"client": "X"})
    check("champ absent : rien n'est écrit", lire(), None)
    pl._poser_typologie(conn, pe, {"typologie_id": test_id})
    check("typologie posée", lire(), test_id)
    pl._poser_typologie(conn, pe, {"typologie_id": str(test_id)})
    check("id en texte accepté", lire(), test_id)
    try:
        pl._poser_typologie(conn, pe, {"typologie_id": 99999})
        check("id inconnu refusé", False, True)
    except HTTPException as e:
        check("id inconnu refusé (400)", e.status_code, 400)
    check("id inconnu : valeur inchangée", lire(), test_id)

    avant, apres = {"typologie_id": None}, {"typologie_id": test_id}
    pl._typologie_journal(conn, avant, apres)
    check("journal : libellés, pas d'id", (avant, apres), ({"typologie": "Non"}, {"typologie": "Test"}))

    check("suppression d'une typologie portée → désactivée", pt.supprimer(conn, test_id), "desactive")
    check("désactivée : reste lisible sur le dossier", pt.libelle(conn, lire()), "Test")
    pl._poser_typologie(conn, pe, {"typologie_id": test_id})
    check("désactivée : le dossier se réenregistre tel quel", lire(), test_id)
    pl._poser_typologie(conn, pe, {"typologie_id": ""})
    check("vide : retour à « - »", lire(), None)
    check("plus portée → supprimée", pt.supprimer(conn, test_id), "supprime")

    t = pt.enregistrer(conn, None, {"libelle": "  Retirage   urgent ", "ordre": 9})
    check("création : espaces normalisés", t["libelle"], "Retirage urgent")
    for body, label in (({"libelle": "retirage URGENT"}, "doublon (casse ignorée) refusé"),
                        ({"libelle": "   "}, "libellé vide refusé")):
        try:
            pt.enregistrer(conn, None, body)
            check(label, False, True)
        except ValueError:
            check(label, True, True)

print()
if FAIL:
    print(f"ECHEC : {len(FAIL)} vérification(s)")
    sys.exit(1)
print("Produits spéciaux : OK")
