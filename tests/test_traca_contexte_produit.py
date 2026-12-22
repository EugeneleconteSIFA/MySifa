"""
Tracabilite : le dossier ne se lit pas sans son prevu.

L'onglet Tracabilite listait la designation du dossier et, dans le detail, les
seules bobines scannees. Deux manques de la meme famille : l'ecran disait ce
qui avait ete CONSOMME sans jamais dire ce qu'il fallait consommer. Devant un
dossier a zero bobine, impossible de distinguer l'oubli du poste qui n'en
consomme pas — c'est pourtant la question que pose un audit.

La colonne « Metrage » et le bloc « Matieres necessaires » viennent donc du
meme calcul que Besoins matieres, par SES fonctions. Ce test verrouille le
fait qu'aucune des deux valeurs n'est recalculee ici : deux ecrans qui
chiffrent separement le meme dossier finissent par en donner deux chiffres, et
c'est le stock qui tranche, des semaines plus tard.

Lancer : python3 tests/test_traca_contexte_produit.py
"""
import os
import sys
import tempfile
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))
os.chdir(RACINE)

# Base jetable : le schema se cree au chargement du shim, jamais sur
# data/production.db.
os.environ["DB_PATH"] = tempfile.NamedTemporaryFile(suffix=".db", delete=False).name
import database  # noqa: F401,E402 — le shim doit etre charge avant tout app.*
from app.core.database import get_db  # noqa: E402
import app.routers.fabrication as fab  # noqa: E402

ko = 0


def check(libelle, obtenu, attendu):
    global ko
    ok = obtenu == attendu
    if not ok:
        ko += 1
    print(f"  {'OK ' if ok else 'KO '} {libelle}")
    if not ok:
        print(f"       attendu : {attendu!r}\n       obtenu  : {obtenu!r}")


with get_db() as conn:
    conn.execute("INSERT OR IGNORE INTO machines (code, nom) VALUES ('T1','Machine test')")
    mid = conn.execute("SELECT id FROM machines WHERE nom='Machine test'").fetchone()[0]
    conn.execute(
        """INSERT INTO fiches_techniques
             (reference, ref_produit_norm, designation, machine, format,
              support, glassine, adhesif, mod_longueur, outil1_nb_front,
              mod_laize, laize)
           VALUES ('PROD-T','prod-t','Etiquette de test','Machine test','100x50',
                   'Frontal 80g','Glassine 62','Acrylique', 100, 4, 330, 330)""")
    conn.execute(
        """INSERT INTO of_imports (of_numero, reference, metrage, qte_etiquettes,
                                   laize, machine)
           VALUES ('OF-T','PROD-T', 12345.6, 40000, 330, 'Machine test')""")
    of_id = conn.execute("SELECT id FROM of_imports").fetchone()[0]
    conn.execute(
        """INSERT INTO planning_entries
             (machine_id, position, reference, client, description, ref_produit,
              statut, of_import_id, format_l, format_h, numero_of)
           VALUES (?, 1, 'D-AVEC-OF', 'Client A', 'Libelle dossier', 'PROD-T',
                   'en_cours', ?, 100, 50, 'OF-T')""", (mid, of_id))
    # Le meme produit, mais sans OF importe : rien a chiffrer, et l'ecran doit
    # le dire plutot que d'afficher un zero.
    conn.execute(
        """INSERT INTO planning_entries
             (machine_id, position, reference, client, description, ref_produit, statut)
           VALUES (?, 2, 'D-SANS-OF', 'Client B', 'Sans OF', 'PROD-T', 'termine')""",
        (mid,))
    conn.commit()

fab.get_current_user = lambda r: {"id": 1, "role": "superadmin", "nom": "Test"}
fab._check_fab_access = lambda u: None
fab.is_admin = lambda u: True


print("\n1. La liste porte le metrage du dossier")
dossiers = {d["reference"]: d for d in fab.get_traceability(request=None)["dossiers"]}
avec = dossiers["D-AVEC-OF"]
sans = dossiers["D-SANS-OF"]
check("le metrage vient de l'OF", avec.get("metrage"), 12345.6)
check("et sa provenance voyage avec lui", avec.get("metrage_source"), "of")
# Sans OF il n'y a ni metrage ni quantite : la fiche seule ne suffit pas.
check("aucun metrage invente sans OF", sans.get("metrage"), None)
check("et la provenance reste vide", sans.get("metrage_source"), None)
# Les champs de fiche ont servi au calcul ; ils ne partent pas au navigateur.
check("la fiche ne fuit pas dans la liste",
      [k for k in avec if k.startswith("ft_")], [])


print("\n2. Le detail dit ce que le dossier devait produire")
ctx = fab.get_traceability(request=None, no_dossier="D-AVEC-OF")["contexte_produit"]
check("meme metrage que la liste", ctx["metrage"], 12345.6)
check("le produit du dossier", ctx["produit_ref"], "PROD-T")
check("sa designation vient de la fiche", ctx["produit_designation"],
      "Etiquette de test")
check("le format du dossier, sans decimale parasite", ctx["format"], "100 × 50")
check("la laize retenue", ctx["laize"], 330.0)

kinds = {m["kind"]: m for m in ctx["matieres"]}
check("le frontal est un besoin", kinds["support"]["libelle"], "Frontal 80g")
check("chiffre sur le metrage du dossier", kinds["support"]["quantite"], 12345.6)
check("en metres lineaires", kinds["support"]["unite"], "ml")
check("la glassine aussi", kinds["glassine"]["libelle"], "Glassine 62")
# L'adhesif se pese : sans grammage sur la matiere, il n'est pas chiffrable —
# et se montre non chiffre plutot que de disparaitre de la liste.
check("l'adhesif figure meme non chiffrable", kinds["adhesif"]["calculable"], False)
check("et il dit ce qui lui manque", bool(kinds["adhesif"]["manque"]), True)

print("\n3. Sans fiche technique rapprochee, rien n'est invente")
with get_db() as conn:
    conn.execute(
        """INSERT INTO planning_entries
             (machine_id, position, reference, client, description, ref_produit, statut)
           VALUES ((SELECT id FROM machines WHERE nom='Machine test'), 3,
                   'D-SANS-FICHE', 'Client C', 'Inconnu', 'PROD-INCONNU', 'attente')""")
    conn.commit()
ctx2 = fab.get_traceability(request=None, no_dossier="D-SANS-FICHE")["contexte_produit"]
check("aucun besoin fabrique", ctx2["matieres"], [])
check("aucun metrage fabrique", ctx2["metrage"], None)


print("\n4. L'ecran de tracabilite montre bien ces deux choses")
js = Path("static/mysifa_prod_core.js").read_text(encoding="utf-8")
# La designation du dossier faisait doublon avec sa reference et poussait le
# reste de la ligne hors de l'ecran : elle cede sa place au metrage.
check("plus de colonne Designation dans la liste",
      "thSort('designation'" in js, False)
check("une colonne Metrage triable a la place",
      "thSort('metrage','Métrage','right')" in js, True)
check("la provenance du metrage se lit au survol",
      "dos.metrage_source==='of'" in js, True)
check("le detail affiche le metrage du dossier",
      "'Métrage dossier'" in js, True)
check("sans effacer le metrage reellement produit",
      "'Métrage produit'" in js, True)
check("le produit et le format y figurent",
      "'Produit'" in js and "ctx.format" in js, True)
check("et le bloc des matieres necessaires",
      "Matières nécessaires" in js, True)


print("\n5. Date de prod, numero d'OF et reference produit dans la liste")
with get_db() as conn:
    mid = conn.execute("SELECT id FROM machines WHERE nom='Machine test'").fetchone()[0]
    conn.execute("INSERT INTO machines (nom, code) VALUES ('Machine deux', 'M2T')")
    mid2 = conn.execute("SELECT id FROM machines WHERE nom='Machine deux'").fetchone()[0]
    for i, (m, ref, st) in enumerate([
            (mid, "D-SAISI", "termine"), (mid, "D-PASSES", "termine"),
            (mid2, "D-PASSES", "termine"), (mid2, "D-DEPLACE", "termine"),
            (mid, "D-PLAN", "termine"), (mid, "D-FUTUR", "attente")]):
        conn.execute(
            """INSERT INTO planning_entries
                 (machine_id, position, reference, client, ref_produit, statut,
                  planned_start, planned_end)
               VALUES (?,?,?,'C','1/0001',?,'2026-01-05T08:00:00','2026-01-06T08:00:00')""",
            (m, 50 + i, ref, st))
    for ref, mach, quand, annule in [
            ("D-SAISI", "Machine test", "2026-02-01T08:00:00", 0),
            ("D-SAISI", "Machine test", "2026-02-03T08:00:00", 0),
            ("D-SAISI", "Machine test", "2026-02-09T08:00:00", 1),
            ("D-PASSES", "Machine test", "2026-03-01T08:00:00", 0),
            ("D-DEPLACE", "Machine test", "2026-04-01T08:00:00", 0)]:
        conn.execute(
            """INSERT INTO production_data
                 (operateur, date_operation, operation, operation_code, machine, no_dossier, est_annule, data)
               VALUES ('Op', ?, '03 Production', '03', ?, ?, ?, '{}')""", (quand, mach, ref, annule))
    conn.commit()
    lignes = [dict(r) for r in conn.execute(
        """SELECT pe.reference, pe.statut, pe.planned_start, pe.planned_end, m.nom AS machine_nom
             FROM planning_entries pe JOIN machines m ON m.id = pe.machine_id
            WHERE pe.position >= 50 ORDER BY pe.position""").fetchall()]
    fab._attacher_dates_prod(conn, lignes)
vu = [((l["date_prod_debut"] or "")[:10], (l["date_prod_fin"] or "")[:10], l["date_prod_source"])
      for l in lignes]
check("plage des saisies, annulees exclues", vu[0], ("2026-02-01", "2026-02-03", "saisie"))
check("saisies de sa machine", vu[1], ("2026-03-01", "2026-03-01", "saisie"))
check("l'autre passe ne prend pas ces saisies", vu[2], ("2026-01-05", "2026-01-06", "planning"))
check("dossier produit sur une autre machine", vu[3], ("2026-04-01", "2026-04-01", "saisie"))
check("termine sans saisie : planning", vu[4], ("2026-01-05", "2026-01-06", "planning"))
check("a produire : pas de date", vu[5], ("", "", None))
for col in ("thSort('ref','N° OF')", "thSort('produit','Réf. produit')", "thSort('date','Date de prod')"):
    check("colonne " + col, col in js, True)


print("\n6. Fiche de tracabilite PDF : un seul document, sur toutes les saisies")
from app.routers import traca  # noqa: E402

with get_db() as conn:
    for i in range(60):
        conn.execute(
            """INSERT INTO production_data
                 (operateur, date_operation, operation, operation_code, machine, no_dossier,
                  quantite_traitee, est_annule, data)
               VALUES ('Op', ?, '03 Production', '03', 'Machine test', 'D-LONG', 10, ?, '{}')""",
            (f"2026-05-{1 + i // 3:02d}T{8 + i % 3:02d}:00:00", 1 if i == 59 else 0))
    conn.execute(
        """INSERT INTO planning_entries (machine_id, position, reference, client, ref_produit, statut)
           VALUES (?, 90, 'D-LONG', 'C', '1/0001', 'termine')""", (mid,))
    conn.commit()
    ch = traca._chaine_dossier(conn, "D-LONG")
    vide = traca._chaine_dossier(conn, "D-INCONNU")
p = ch["production"]
check("resume au-dela de 50 saisies, annulees exclues",
      (p["nb_saisies"], p["quantite"], p["fin"]), (59, 590.0, "2026-05-20T09:00:00"))
check("les saisies ne rendent pas la chaine incomplete", ch["synthese"]["tronque"], False)
check("reference produit dans la chaine", ch["dossier"]["ref_produit"], "1/0001")
check("dossier sans saisie : pas de production", vide["production"], None)

fab.get_current_user = lambda request: {"id": 1, "role": "superadmin"}
rapport = fab.get_tracabilite_dossier("D-LONG", None)
check("le rapport du dossier porte la meme chaine", rapport["chaine"], ch)
for page in ("prod_page.py", "planning_page.py", "fabrication_page.py"):
    src = Path("app/web", page).read_text(encoding="utf-8")
    check(page + " charge la fiche PDF", "mysifa_traceur_pdf.js?v=" in src, True)
    check(page + " n'imprime plus l'ecran", "window.print()\">Exporter PDF" in src
          or "onClick:()=>window.print()},\n            'Exporter PDF'" in src, False)
check("MyProd non plus", "window.print()},'Exporter PDF'" in js, False)


print()
if ko:
    print(f"ECHEC — {ko} verification(s) en erreur.")
    sys.exit(1)
print("Tous les cas passent.")
