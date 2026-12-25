"""
Rattachement automatique devis ↔ planning.

Ce que ce test garde :
- papier et colle, lus dans le nom du fichier du devis et dans l'OF, départagent
  deux devis au même format ;
- un papier contraire (vélin contre thermique) empêche la proposition ;
- deux versions d'un même devis ne bloquent plus le rattachement : la plus
  récente antérieure à la production l'emporte ;
- deux devis différents également plausibles : aucune proposition ;
- un couple rejeté n'est jamais reproposé, même après relance du moteur ;
- une liaison décidée par quelqu'un n'est jamais touchée.

Lancer : python3 tests/test_devis_rapprochement.py
"""

import contextlib
import io
import os
import sys
import tempfile
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))
os.chdir(RACINE)

db = tempfile.NamedTemporaryFile(suffix=".db", delete=False).name
os.environ["DB_PATH"] = db
import config; config.DB_PATH = db                      # noqa: E402,E702
import database                                          # noqa: E402,F401
import app.core.database as dbmod                        # noqa: E402
dbmod.DB_PATH = db
with contextlib.redirect_stdout(io.StringIO()):
    dbmod.init_db()

from database import get_db                              # noqa: E402
from app.services.devis_rapprochement import (           # noqa: E402
    caracteristiques_devis, caracteristiques_entree, evaluer, meilleur_devis,
    signature_produit, vocabulaire,
)

FAIL = []


def check(label, got, expected):
    ok = got == expected
    print(("ok   " if ok else "KO   ") + label.ljust(64) + f"{got}"
          + ("" if ok else f"   (attendu {expected})"))
    if not ok:
        FAIL.append(label)


MATIERES = ["THERMIQUE ECO", "THERMIQUE ECO", "THERMIQUE PRO", "THERMIQUE PRO",
            "VELIN ETIWELL", "VELIN H400", "Couché", "Couché Perm", "PP 95µ BLANC MAT",
            "PP100 MAT"]
ADHESIFS = ["Permanent 2028Y - 19", "Permanent", "Enlevable 1408 -22", "Enlevable",
            "Congélation 1340 - 22", "Congélation 2030-30"]
VOC = vocabulaire(MATIERES, ADHESIFS)

print("\n1. Vocabulaire tiré des OF")
check("familles", sorted(VOC["familles"]), ["couche", "pp", "thermique", "velin"])
check("types de colle", sorted(VOC["colles"]), ["congelation", "enlevable", "permanent"])

print("\n2. Lecture du nom de fichier")
cd = caracteristiques_devis(
    {"filename": "50x60 mm thermique pro permanent M76 B5000 3.705.000 12-10-2026.xlsx"}, VOC)
check("famille", cd["famille"], "thermique")
check("qualificatif", cd["qualificatif"], "pro")
check("colle", cd["colles"], ["permanent"])
cd = caracteristiques_devis(
    {"filename": "75x52 mm Thermique protégé congélation 22g M76 qté 12.000.000.xlsx"}, VOC)
check("« protégé » reconnu comme qualificatif", cd["qualificatif"], "protege")
check("congélation", cd["colles"], ["congelation"])
ce = caracteristiques_entree({"matiere": "VELIN Enlevable R400", "adhesif": None}, VOC)
check("colle lue dans la matière quand l'adhésif manque", ce["colle"], "enlevable")
check("signature sans date ni quantité",
      signature_produit("100x149mm thermique éco 1408 B1200 M76 3.600.000 05-10-2026.xlsx")
      == signature_produit("100x149mm thermique éco 1408 B1200 M76 2.900.000 06-10-2026.xlsx"),
      True)

ENTREE = {"id": 1, "client": "GRAND FRAIS", "format_l": 50, "format_h": 60, "laize": 470,
          "planned_start": "2026-10-20", "matiere": "THERMIQUE PRO",
          "adhesif": "Permanent 2028Y - 19"}


def devis(i, fichier, **k):
    d = {"id": i, "filename": fichier, "client": "Grand Frais", "format_h": 60,
         "format_v": 50, "laize": 470, "date_devis": "2026-10-12"}
    d.update(k)
    return d


print("\n3. Papier et colle départagent deux devis au même format")
bon = devis(10, "50x60 mm thermique pro permanent M76 B5000 3.705.000 12-10-2026.xlsx")
mauvais = devis(11, "50x60 mm thermique eco enlevable M76 B5000 3.705.000 12-10-2026.xlsx")
p = meilleur_devis([bon, mauvais], ENTREE, VOC)
check("le devis au bon papier et à la bonne colle", p and p["devis_id"], 10)
check("motif cite papier et colle",
      bool(p and "papier thermique pro" in p["motif"] and "colle permanent" in p["motif"]), True)

print("\n3 bis. Validation automatique")
check("format, laize, client et matière identiques : validé d'office",
      bool(p and p.get("identique")), True)
autre_client = devis(14, "50x60 mm thermique pro permanent 12-10-2026.xlsx", client="Bricorama")
p2 = meilleur_devis([autre_client], ENTREE, VOC)
check("client différent : proposé mais pas validé", (bool(p2), bool(p2 and p2.get("identique"))),
      (True, False))
sans_qualif = devis(15, "50x60 mm thermique permanent 12-10-2026.xlsx")
p3 = meilleur_devis([sans_qualif], ENTREE, VOC)
check("matière incomplète (thermique sans « pro ») : pas validé",
      bool(p3 and p3.get("identique")), False)

print("\n4. Papier contraire")
velin = devis(12, "50x60 velin permanent 12-10-2026.xlsx")
check("vélin contre thermique : pas de proposition", meilleur_devis([velin], ENTREE, VOC), None)
check("score inférieur au même devis sans papier lisible",
      evaluer(velin, ENTREE, VOC)["score"]
      < evaluer(devis(13, "50x60 12-10-2026.xlsx"), ENTREE, VOC)["score"], True)

print("\n5. Versions successives d'un même devis")
v1 = devis(20, "50x60 mm thermique pro permanent M76 B5000 3.000.000 05-10-2026.xlsx",
           date_devis="2026-10-05")
v2 = devis(21, "50x60 mm thermique pro permanent M76 B5000 3.705.000 12-10-2026.xlsx",
           date_devis="2026-10-12")
v3 = devis(22, "50x60 mm thermique pro permanent M76 B5000 3.705.000 25-10-2026.xlsx",
           date_devis="2026-10-25")
p = meilleur_devis([v1, v2, v3], ENTREE, VOC)
check("la plus récente avant la production", p and p["devis_id"], 21)

print("\n6. Deux produits différents également plausibles")
a = devis(30, "50x60 mm thermique pro permanent tabac 12-10-2026.xlsx")
b = devis(31, "50x60 mm thermique pro permanent fromage 12-10-2026.xlsx")
check("aucune proposition", meilleur_devis([a, b], ENTREE, VOC), None)

print("\n7. Moteur sur la base : rejets et décisions humaines")
from app.routers.rentabilite import rapprocher           # noqa: E402

with get_db() as conn:
    mid = conn.execute("INSERT INTO machines (nom, code, actif) VALUES ('M test','MT',1)").lastrowid
    for m, adh in [("THERMIQUE PRO", "Enlevable 1408 -22")] * 2 + [("THERMIQUE PRO", "Permanent 2028Y - 19")] * 3:
        conn.execute("INSERT INTO of_imports (matiere, adhesif_label) VALUES (?,?)", (m, adh))
    of_id = conn.execute("SELECT MAX(id) FROM of_imports").fetchone()[0]
    e1 = conn.execute(
        "INSERT INTO planning_entries (machine_id, position, reference, client, format_l, format_h, "
        "laize, planned_start, of_import_id) VALUES (?,?,'R1',?,?,?,?,?,?)",
        (mid, 1, "GRAND FRAIS", 50, 60, 470, "2026-10-20", of_id)).lastrowid
    e2 = conn.execute(
        "INSERT INTO planning_entries (machine_id, position, reference, client, format_l, format_h, "
        "laize, planned_start, of_import_id) VALUES (?,?,'R2',?,?,?,?,?,?)",
        (mid, 2, "GRAND FRAIS", 50, 60, 470, "2026-10-21", of_id)).lastrowid
    ids = []
    for f, dt in [("50x60 mm thermique pro permanent 12-10-2026.xlsx", "2026-10-12"),
                  ("50x60 mm thermique pro enlevable 01-09-2026.xlsx", "2026-09-01")]:
        ids.append(conn.execute(
            "INSERT INTO devis (filename, client, date_devis, format_h, format_v, laize, "
            "imported_at) VALUES (?,?,?,?,?,?,?)",
            (f, "Grand Frais", dt, 60, 50, 470, "2026-10-12")).lastrowid)
    conn.commit()

    r = rapprocher(conn)
    liens = {x["planning_entry_id"]: dict(x) for x in conn.execute("SELECT * FROM rent_links")}
    check("les deux dossiers rattachés au même devis (refabrication)",
          [liens.get(e1, {}).get("devis_id"), liens.get(e2, {}).get("devis_id")], [ids[0], ids[0]])
    check("identiques : validés d'office par le moteur",
          (liens[e1]["origine"], liens[e1]["valide_par"], bool(liens[e1]["valide_at"])),
          ("auto", "auto:identique", True))
    check("compteur de validations", r["validees"], 2)

    # Rejet sur e1, comme le fait DELETE /links/{id}
    conn.execute("INSERT INTO rent_rejets (planning_entry_id, devis_id) VALUES (?,?)", (e1, ids[0]))
    conn.execute("DELETE FROM rent_links WHERE planning_entry_id=?", (e1,))
    # e2 relu par quelqu'un
    conn.execute("UPDATE rent_links SET valide_at='2026-10-15', valide_par='eugene' "
                 "WHERE planning_entry_id=?", (e2,))
    conn.commit()
    rapprocher(conn)
    liens = {x["planning_entry_id"]: dict(x) for x in conn.execute("SELECT * FROM rent_links")}
    check("devis rejeté jamais reproposé", liens.get(e1, {}).get("devis_id") != ids[0], True)
    check("liaison confirmée intacte", liens[e2]["valide_at"], "2026-10-15")

print("\n8. Notification « Dossiers à venir sans devis » (superadmin)")
from app.services import notifications as notif          # noqa: E402

with get_db() as conn:
    # e1 n'a plus de devis (rejeté plus haut), e2 en a un. Les deux sont
    # planifiés en octobre 2026 ; on en ajoute un à venir sans devis, et un
    # créneau du même groupe qui ne doit pas compter deux fois.
    futur = conn.execute(
        "INSERT INTO planning_entries (machine_id, position, reference, client, format_l, format_h, "
        "laize, planned_start, group_id) VALUES (?,3,'R3','X',10,10,100,'2099-01-05','g-futur')",
        (mid,)).lastrowid
    conn.execute(
        "INSERT INTO planning_entries (machine_id, position, reference, client, format_l, format_h, "
        "laize, planned_start, group_id) VALUES (?,4,'R3b','X',10,10,100,'2099-01-06','g-futur')",
        (mid,))
    passe = conn.execute(
        "INSERT INTO planning_entries (machine_id, position, reference, client, format_l, format_h, "
        "laize, planned_start) VALUES (?,5,'R4','Y',10,10,100,'2020-01-01')", (mid,)).lastrowid
    conn.commit()
    ids_avenir = notif.dossiers_a_venir_sans_devis(conn)
    check("dossier à venir sans devis : compté", futur in ids_avenir, True)
    check("dossier passé sans devis : pas compté", passe in ids_avenir, False)
    check("dossier avec devis : pas compté", e2 in ids_avenir, False)
    check("un groupe fractionné compte une fois", len([i for i in ids_avenir if i >= futur]), 1)
    n, sig = notif._compter_devis_a_traiter(conn)
    check("la notification compte la même liste", n, len(ids_avenir))
    regle = notif.regles(conn).get("prod.devis_a_traiter") or {}
    check("règle seedée active pour le superadmin", (regle.get("actif"), regle.get("roles")),
          (True, ["superadmin"]))

print("\n9. Prix au mille, article, format du nom, client dans un autre ordre")
# `evaluer` garde sa lecture dans la ligne elle-même : une copie modifiée doit
# repartir sans elle, comme une ligne fraîche de la base.
ENTREE = {k: v for k, v in ENTREE.items() if not k.startswith("_")}
from app.services import devis_prix_commande as dpc       # noqa: E402
from app.services.devis_rapprochement import cotes_du_nom, proposer  # noqa: E402

check("format lu dans le nom", cotes_du_nom("65x65 couché permanent 05-08-2026.xlsx"), [65.0, 65.0])
check("rond lu dans le nom", cotes_du_nom("38 mm RONDS Couché permanent.xlsx"), [38.0, 38.0])
check("quantité et date ne font pas un format", cotes_du_nom("velin 3.705.000 12-10-2026.xlsx"), [])
check("article malgré le conditionnement", dpc.article("1153/0005 - box de 510 000"), ("1153", "5"))
check("marchés abrégés", dpc.marches("M. 784 + M. 795 - L1", "M760 + Stock", "Marché 798- L3"),
      ["784", "795", "760", "798"])
check("une machine n'est pas un marché", dpc.marches("9932980 - L12", "PP M76 B5000"), [])

TARIFS = [
    {"origine": "commande", "numero": "9932980", "article": ("954", "110"), "prix": 3.26, "jour": "2026-12-01"},
    {"origine": "marché", "numero": "798", "article": ("1068", "5"), "prix": 3.82, "jour": "2026-11-25"},
    {"origine": "commande", "numero": "9930001", "article": ("1153", "5"), "prix": 4.0, "jour": "2026-01-05"},
    {"origine": "commande", "numero": "9930002", "article": ("1153", "5"), "prix": 4.2, "jour": "2026-06-05"},
    {"origine": "commande", "numero": "9930003", "article": ("1153", "5"), "prix": 9.9, "jour": "2027-01-05"}]
px = dpc.prix_des_dossiers([
    {"id": 1, "reference": "9932980 - L12", "ref_produit": "954/0110"},
    {"id": 2, "reference": "Marché 798 - L1", "ref_produit": "1068/0005"},
    {"id": 3, "reference": "Stock 1153/0005", "ref_produit": "1153/0005 - box", "planned_start": "2026-12-01"},
    {"id": 4, "reference": "9932980 - L13", "ref_produit": "954/0999"}], TARIFS)
check("prix de la commande, sur l'article", (px[1]["prix"], px[1]["fort"]), ([3.26], True))
check("prix du marché", (px[2]["prix"], px[2]["source"]), ([3.82], "marché 798"))
check("stock : dernier prix AVANT la production, indice faible", (px[3]["prix"], px[3]["fort"]), ([4.2], False))
check("article inconnu : aucun prix", 4 in px, False)

E65 = {"id": 1, "client": "NANOTERA/MONOPRIX", "format_l": 65, "format_h": 65, "laize": 510,
       "planned_start": "2026-12-10", "prix_vendu": px[1]}


def nano(i, fichier, prix, dt, **k):
    return {"id": i, "filename": fichier, "client": "Nanotera - Elpev", "format_h": 64, "format_v": 64,
            "laize": 510, "date_devis": dt, "prix_mille": prix, **k}


n1 = nano(1, "65x65 couché permanent 7 séries 1.435.000 05-08-2026.xlsx", [4.78, 5.02], "2026-08-05")
n2 = nano(2, "65x65 couché permanent 7 séries 5.460.000 20-11-2026.xlsx", [3.11, 3.26, 3.43], "2026-11-20")
r = proposer([n1, n2], [E65], [], VOC)
check("65×65 du nom, 64×64 du classeur : le devis au bon prix, validé",
      (r[0]["devis_id"], r[0]["valide"], r[0]["valide_par"]), (2, True, "prix"))
r = proposer([n1], [E65], [], VOC)
check("prix différent : jamais validé, et le motif le dit",
      (r[0]["valide"], "prix différent : 3,26 € vendu, 3,43" in r[0]["motif"] or "3,26 € vendu" in r[0]["motif"])
      if r else (False, True), (False, True))
b2 = devis(40, "50x60 mm thermique pro permanent 12-10-2026.xlsx", prix_mille=[9.0])
e2p = {**ENTREE, "prix_vendu": {"prix": [5.0], "fort": True, "source": "commande 9930000", "jour": "2026-10-13"}}
B2 = dict(b2)
r = proposer([dict(B2)], [dict(e2p)], [], VOC)
check("tout identique sauf le prix : proposé, plus validé", (bool(r), r[0]["valide"]), (True, False))
r = proposer([{**B2, "client": "Bricorama", "prix_mille": [5.0]}], [dict(e2p)], [], VOC)
check("même prix mais autre client : pas validé", r[0]["valide"], False)
r = proposer([{**B2, "prix_mille": [5.0]}, devis(41, "Correction 50x60 mm thermique pro permanent 12-10-2026.xlsx",
             prix_mille=[5.0])], [dict(e2p)], [], VOC)
check("deux fichiers différents au même prix : proposé, pas validé", (len(r), r[0]["valide"]), (1, False))
r = proposer([{**B2, "filename": "50x60 mm thermique pro enlevable 12-10-2026.xlsx", "prix_mille": [5.0]}],
             [dict(e2p)], [], VOC)
check("bon prix mais colle contraire : proposé, pas validé", (len(r), bool(r) and r[0]["valide"]), (1, False))
r = proposer([{**B2, "prix_mille": [5.0], "date_devis": "2026-12-01"}], [dict(e2p)], [], VOC)
check("devis fait bien après la commande : proposé, pas validé",
      (r[0]["valide"], "après la commande" in r[0]["motif"]), (False, True))
r = proposer([{**B2, "prix_mille": [5.0], "filename": "50x160 mm thermique pro permanent 12-10-2026.xlsx"}],
             [dict(e2p)], [], VOC)
check("nom et classeur en désaccord sur le format : pas validé", r[0]["valide"], False)
faible = {**e2p, "prix_vendu": {**e2p["prix_vendu"], "fort": False}}
check("prix d'un achat antérieur : appoint, ne valide rien",
      evaluer({**B2, "prix_mille": [5.0]}, faible, VOC)["prix_egal"], None)
mc = {**ENTREE, "client": "ARRIVE - Maitre coq"}
check("mêmes mots, autre ordre : même client",
      evaluer(devis(42, "50x60.xlsx", client="Maitre Coq - Arrivé SAS"), mc, VOC)["client_ok"], True)
check("un seul mot commun : pas le même client",
      evaluer(devis(43, "50x60.xlsx", client="Carrefour France"), {**ENTREE, "client": "GLS France"}, VOC)["client_ok"], False)
avec = evaluer(dict(B2), {**ENTREE, "devis_article": {40}}, VOC)
check("article déjà rattaché à ce devis : dit dans le motif", "déjà rattaché" in avec["motif"], True)

print()
if FAIL:
    print(f"ÉCHEC — {len(FAIL)} contrôle(s) en défaut")
    sys.exit(1)
print("TOUT EST VERT")
