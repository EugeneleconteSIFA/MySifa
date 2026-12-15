"""
Memoire produit : rattachement dossier -> reference, materialisation figee,
savoirs et scans.

Lancer : python3 tests/test_produit_memoire.py
(comme test_migrations_fichiers.py, le script pilote un demarrage complet de
la base — il ne passe pas par unittest)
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

FAIL = []


def check(label, got, expected):
    ok = got == expected
    print(("ok   " if ok else "KO   ") + label.ljust(58) + f"{got}"
          + ("" if ok else f"   attendu {expected}"))
    if not ok:
        FAIL.append(label)


db = tempfile.NamedTemporaryFile(suffix=".db", delete=False).name
os.environ["DB_PATH"] = db
import config; config.DB_PATH = db
import app.core.database as dbmod; dbmod.DB_PATH = db
with contextlib.redirect_stdout(io.StringIO()):
    dbmod.init_db()

from app.services import produit_memoire as pm

print("--- tables creees par la migration ---")
with dbmod.get_db() as conn:
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
for t in ("produit_series", "produit_documents", "produit_savoirs", "produit_savoirs_utile"):
    check(f"table {t}", t in tables, True)

# ── Jeu d'essai : deux productions de la meme reference, sur deux dossiers ───
REF = "1013/0068"

with dbmod.get_db() as conn:
    # La migration seede deja des machines : on en pose une a nous, avec un id
    # hors de portee du seed, pour ne dependre d'aucun contenu par defaut.
    conn.execute("INSERT OR REPLACE INTO machines (id, nom, code) VALUES (991, 'Cohesio 2', 'CO2')")
    for i, (dos, of_num) in enumerate(((("D-1001"), "9932056"), (("D-1002"), "9932100")), start=1):
        conn.execute(
            "INSERT INTO of_imports (id, of_numero, reference, machine, matiere, ref_adhesif, "
            "outil_1_forme, outil_1_numero, date_import) VALUES (?,?,?,?,?,?,?,?,?)",
            (i, of_num, REF, "Cohesio 2", "PPBLANC", "2028Y", "Rectangle", "F-77", "2026-01-01"),
        )
        conn.execute(
            "INSERT INTO planning_entries (machine_id, position, reference, client, description, "
            "duree_heures, statut, ref_produit, numero_of, of_import_id) "
            "VALUES (991, ?, ?, 'CLIENT TEST', 'Etiquette logistique', 8, 'termine', ?, ?, ?)",
            (i, dos, REF + " - COHESIO 2", of_num, i),
        )
    conn.commit()

    # Le trigger de la migration v101 alimente ref_produit_norm tout seul.
    norm = conn.execute(
        "SELECT ref_produit_norm FROM planning_entries WHERE reference='D-1001'"
    ).fetchone()[0]
check("ref_produit_norm alimente par le trigger", norm, REF)

print("--- resolution dossier -> reference produit ---")
with dbmod.get_db() as conn:
    ctx = pm.contexte_dossier(conn, "D-1001")
check("ref produit resolue", ctx["ref_produit_norm"], REF)
check("machine resolue", ctx["machine"], "Cohesio 2")
check("OF rattache", ctx["of_import_id"], 1)

with dbmod.get_db() as conn:
    inconnu = pm.contexte_dossier(conn, "DOSSIER-INEXISTANT")
check("dossier inconnu non rattache", inconnu["ref_produit_norm"], None)

print("--- saisies de production ---")


def saisie(conn, dos, code, label, quand, **extra):
    cols = ["operateur", "date_operation", "operation", "operation_code",
            "operation_category", "machine", "no_dossier", "data"]
    vals = ["DUPONT", quand, f"{code} - {label}", code,
            "arret" if code in ("50", "54") else ("calage" if code == "02" else "production"),
            "Cohesio 2", dos, "{}"]
    for k, v in extra.items():
        cols.append(k)
        vals.append(v)
    conn.execute(
        f"INSERT INTO production_data ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
        vals,
    )


with dbmod.get_db() as conn:
    saisie(conn, "D-1001", "01", "Debut de production", "2026-03-12T08:00:00", metrage_prevu=1000)
    saisie(conn, "D-1001", "02", "Calage", "2026-03-12T08:10:00")
    saisie(conn, "D-1001", "03", "Production", "2026-03-12T09:00:00",
           commentaire="Contre-partie a regler 2/10e plus bas.")
    saisie(conn, "D-1001", "54", "Probleme Impressions", "2026-03-12T10:00:00")
    saisie(conn, "D-1001", "03", "Production", "2026-03-12T10:30:00")
    saisie(conn, "D-1001", "89", "Fin de production", "2026-03-12T12:00:00",
           metrage_reel=13400, quantite_traitee=42000)

    saisie(conn, "D-1002", "01", "Debut de production", "2026-05-04T08:00:00", metrage_prevu=13400)
    saisie(conn, "D-1002", "02", "Calage", "2026-05-04T08:20:00")
    saisie(conn, "D-1002", "03", "Production", "2026-05-04T09:00:00")
    saisie(conn, "D-1002", "54", "Probleme Impressions", "2026-05-04T10:15:00")
    saisie(conn, "D-1002", "89", "Fin de production", "2026-05-04T11:30:00",
           metrage_reel=22000, quantite_traitee=25000)
    conn.commit()

print("--- materialisation d'une serie ---")
with dbmod.get_db() as conn:
    s1 = pm.materialiser_serie(conn, "D-1001", cloture_par="DUPONT")
check("serie materialisee", bool(s1), True)
check("serie rattachee a la reference", s1["ref_produit_norm"], REF)
check("machine dans la serie", s1["machine"], "Cohesio 2")
check("calage compte", s1["temps_calage_min"] > 0, True)
check("outillage capture", "outil_1_numero" in (s1["outillage"] or ""), True)
check("commentaire capture", "Contre-partie" in (s1["commentaires"] or ""), True)

with dbmod.get_db() as conn:
    pm.materialiser_serie(conn, "D-1001", cloture_par="DUPONT")
    n = conn.execute("SELECT COUNT(*) FROM produit_series WHERE no_dossier='D-1001'").fetchone()[0]
check("materialisation rejouable sans doublon", n, 1)

with dbmod.get_db() as conn:
    rattrapage = pm.rattraper_series(conn)
check("rattrapage materialise le dossier restant", rattrapage["materialisees"], 1)
with dbmod.get_db() as conn:
    check("rattrapage idempotent", pm.rattraper_series(conn)["materialisees"], 0)

print("--- apercu vu depuis Saisieprod ---")
with dbmod.get_db() as conn:
    ap = pm.apercu_pour_dossier(conn, "D-1002")
check("historique disponible sur D-1002", ap["disponible"], True)
check("une seule serie anterieure", ap["nb_series"], 1)

with dbmod.get_db() as conn:
    ap_seul = pm.apercu_pour_dossier(conn, "DOSSIER-INEXISTANT")
check("pas de bouton sur un dossier non rattache", ap_seul["disponible"], False)

print("--- resume produit ---")
with dbmod.get_db() as conn:
    res = pm.resume_produit(conn, REF)
check("deux series sur la reference", res["nb_series"], 2)
check("machine listee", res["machines"], ["Cohesio 2"])
check("mediane de calage calculee", res["medianes"]["calage_min"] is not None, True)
codes = [a["code"] for a in res["arrets_recurrents"]]
check("arret 54 detecte comme recurrent", "54" in codes, True)
if "54" in codes:
    a54 = [a for a in res["arrets_recurrents"] if a["code"] == "54"][0]
    check("54 present sur les 2 series", a54["series"], 2)

print("--- savoirs ---")
with dbmod.get_db() as conn:
    conn.execute(
        "INSERT INTO produit_savoirs (ref_produit_norm, type, texte, auteur, created_at) "
        "VALUES (?,?,?,?,?)",
        (REF, "reglage", "Contre-partie 2/10e plus bas.", "DUPONT", pm.now_iso()),
    )
    conn.commit()
    savoirs = pm.savoirs_produit(conn, REF)
check("savoir visible", len(savoirs), 1)
check("libelle de type resolu", savoirs[0]["type_label"], "Reglage")

with dbmod.get_db() as conn:
    conn.execute("UPDATE produit_savoirs SET obsolete=1 WHERE id=1")
    conn.commit()
    check("savoir perime masque par defaut", len(pm.savoirs_produit(conn, REF)), 0)
    check("savoir perime toujours lisible", len(pm.savoirs_produit(conn, REF, True)), 1)

print("--- notes de dossier : encart, contexte et pieces jointes ---")
# Deux notes ecrites sur la meme production doivent se lire ensemble, sous la
# date, la machine et l'operateur de CETTE production. C'est le contexte qui
# permet de decider si le conseil s'applique encore.
with dbmod.get_db() as conn:
    check("table produit_savoirs_pieces",
          "produit_savoirs_pieces" in {r[0] for r in conn.execute(
              "SELECT name FROM sqlite_master WHERE type='table'")}, True)
    for texte in ("Echenillage casse en fin de bobine.", "Contre-lame a 2/10e."):
        conn.execute(
            "INSERT INTO produit_savoirs (ref_produit_norm, type, texte, auteur, "
            "no_dossier_source, created_at) VALUES (?,?,?,?,?,?)",
            (REF, "piege", texte, "MARTIN", "D-1001", pm.now_iso()),
        )
    conn.commit()
    notes = [n for n in pm.savoirs_produit(conn, REF) if n["no_dossier_source"] == "D-1001"]
check("deux notes sur le meme dossier", len(notes), 2)
check("la machine de la production remonte", notes[0]["dossier_machine"], "Cohesio 2")
check("l'operateur de la production remonte",
      "DUPONT" in (notes[0]["dossier_operateurs"] or []), True)
check("la date de production remonte", bool(notes[0]["dossier_date"]), True)
check("aucune piece jointe au depart", notes[0]["pieces"], [])

with dbmod.get_db() as conn:
    conn.execute(
        "INSERT INTO produit_savoirs_pieces (savoir_id, fichier, fichier_origine, mime, "
        "taille_octets, est_image, auteur, created_at) VALUES (?,?,?,?,?,?,?,?)",
        (notes[0]["id"], "note_x.jpg", "defaut rive gauche.jpg", "image/jpeg",
         120000, 1, "MARTIN", pm.now_iso()),
    )
    conn.commit()
    pieces = pm.pieces_savoirs(conn, [notes[0]["id"], notes[1]["id"]])
    relu = [n for n in pm.savoirs_produit(conn, REF) if n["id"] == notes[0]["id"]][0]
check("la piece se rattache a sa note", len(pieces.get(notes[0]["id"], [])), 1)
check("l'autre note reste sans piece", pieces.get(notes[1]["id"], []), [])
check("la piece est portee par la note relue", len(relu["pieces"]), 1)
check("photo reconnue comme image", relu["pieces"][0]["est_image"], True)

# Un dossier jamais materialise (en cours) doit quand meme titrer son encart :
# c'est celui sur lequel on est en train d'ecrire.
with dbmod.get_db() as conn:
    conn.execute(
        "INSERT INTO planning_entries (machine_id, position, reference, client, description, "
        "duree_heures, statut, ref_produit, numero_of) "
        "VALUES (991, 30, 'D-2003', 'CLIENT TEST', 'Autre produit', 8, 'en_cours', ?, '')",
        ("9999/0001 - COHESIO 2",),
    )
    conn.commit()
    ctx = pm.contexte_notes_dossiers(conn, ["D-1001", "D-2003"])
check("contexte d'un dossier clos", ctx["D-1001"]["machine"], "Cohesio 2")
check("contexte d'un dossier en cours", ctx["D-2003"]["machine"], "Cohesio 2")

print("--- taux de rattachement ---")
with dbmod.get_db() as conn:
    taux = pm.taux_rattachement(conn)
check("deux dossiers termines", taux["dossiers_termines"], 2)
check("deux series", taux["series_materialisees"], 2)
check("taux a 100 %", taux["taux"], 1.0)
check("une reference multi-series", taux["references_multi_series"], 1)

print("--- diagnostic : reference qui a tourne mais pas encore reprise ---")
with dbmod.get_db() as conn:
    conn.execute("DELETE FROM produit_series")
    conn.commit()
    manquants = pm.dossiers_non_materialises(conn, REF)
check("les deux dossiers sont vus comme a reprendre", sorted(manquants), ["D-1001", "D-1002"])

print("--- rattrapage par lots (limit + offset) ---")
with dbmod.get_db() as conn:
    lot1 = pm.rattraper_series(conn, limit=1, offset=0)
    lot2 = pm.rattraper_series(conn, limit=1, offset=0)
check("premier lot", lot1["materialisees"], 1)
check("second lot", lot2["materialisees"], 1)
with dbmod.get_db() as conn:
    check("plus rien a reprendre", pm.dossiers_non_materialises(conn, REF), [])
    check("les deux series sont la", pm.taux_rattachement(conn)["series_materialisees"], 2)

print("--- materialisation a la volee (plus de rattrapage a lancer) ---")
# Le geste que ce bloc supprime : ouvrir un dossier, ne rien voir, aller
# chercher un bouton « Lancer le rattrapage » reserve au superadmin, revenir.
with dbmod.get_db() as conn:
    conn.execute("DELETE FROM produit_series")
    conn.commit()
with dbmod.get_db() as conn:
    ap = pm.apercu_pour_dossier(conn, "D-1002")
check("l'apercu materialise la serie manquante et la voit", ap["nb_series"], 1)
check("le signalement « deja produit » apparait sans geste", ap["disponible"], True)
with dbmod.get_db() as conn:
    check("plus rien a reprendre sur cette reference",
          pm.dossiers_non_materialises(conn, REF), [])
    # Idempotence : une seconde ouverture ne doit rien reecrire ni dupliquer.
    check("seconde ouverture sans effet", pm.assurer_series_reference(conn, REF), 0)

print("--- dossier dont les saisies portent le numero d'OF ---")
# Saisieprod et le planning ecrivent `numero_of or reference` dans
# production_data. Un dossier dont les deux valeurs different ne remontait
# nulle part : il avait produit, et la memoire produit le disait vierge.
with dbmod.get_db() as conn:
    conn.execute(
        "INSERT INTO planning_entries (machine_id, position, reference, client, description, "
        "duree_heures, statut, ref_produit, numero_of) "
        "VALUES (991, 9, 'D-9001', 'CLIENT TEST', 'Etiquette logistique', 8, 'termine', ?, '9932777')",
        (REF + " - COHESIO 2",),
    )
    conn.commit()
    saisie(conn, "9932777", "01", "Debut de production", "2026-03-02T06:00:00")
    saisie(conn, "9932777", "03", "Production", "2026-03-02T07:00:00")
    saisie(conn, "9932777", "89", "Fin de production", "2026-03-02T15:00:00")
    conn.commit()
with dbmod.get_db() as conn:
    vus = pm.dossiers_non_materialises(conn, REF)
check("le dossier est vu par sa cle de saisie", vus, ["9932777"])
with dbmod.get_db() as conn:
    check("il se materialise sans rattrapage global",
          pm.assurer_series_reference(conn, REF), 1)
    check("plus rien a reprendre", pm.dossiers_non_materialises(conn, REF), [])

print("--- ou en sont les autres dossiers de la reference ---")
# Le doute a l'origine de ce bloc : quatre dossiers de la reference au
# planning, deux lignes dans la fiche. Les deux autres n'ont simplement pas
# encore cloture — encore faut-il que la fiche le dise.
with dbmod.get_db() as conn:
    conn.execute(
        "INSERT INTO planning_entries (machine_id, position, reference, client, description, "
        "duree_heures, statut, ref_produit, numero_of) "
        "VALUES (991, 20, 'D-9100', 'CLIENT TEST', 'Etiquette logistique', 8, 'en_cours', ?, '')",
        (REF + " - COHESIO 2",),
    )
    conn.execute(
        "INSERT INTO planning_entries (machine_id, position, reference, client, description, "
        "duree_heures, statut, ref_produit, numero_of) "
        "VALUES (991, 21, 'D-9200', 'CLIENT TEST', 'Etiquette logistique', 8, 'attente', ?, '')",
        (REF + " - COHESIO 2",),
    )
    conn.commit()
    # D-9100 a demarre mais n'a pas cloture : ni 89, ni serie.
    saisie(conn, "D-9100", "01", "Debut de production", "2026-04-01T06:00:00")
    saisie(conn, "D-9100", "03", "Production", "2026-04-01T07:00:00")
    conn.commit()
with dbmod.get_db() as conn:
    dr = pm.dossiers_reference(conn, REF)
check("cinq dossiers portent la reference", dr["total"], 5)
check("trois ont produit", dr["produits"], 3)
check("un est en cours", dr["en_cours"], 1)
check("un n'a pas encore tourne", dr["a_venir"], 1)
check("le total se repartit sans reste",
      dr["produits"] + dr["en_cours"] + dr["a_venir"], dr["total"])
check("un dossier en cours ne cree pas de serie",
      "D-9100" in [x["no_dossier"] for x in dr["dossiers"] if x["etat"] == "en_cours"], True)

print("--- notes signalees au planning ---")
with dbmod.get_db() as conn:
    avant = (pm.compte_notes(conn, [REF]).get(REF) or {}).get("notes", 0)
    now = pm.now_iso()
    for texte, alerte, obsolete in (("Reclamation enroulement : verifier le sens", 1, 0),
                                    ("Reglage pression 2/10e", 0, 0),
                                    ("Ancienne alerte", 1, 1)):
        conn.execute(
            "INSERT INTO produit_savoirs (ref_produit_norm, type, texte, auteur, created_at, "
            "alerte_planning, obsolete) VALUES (?,?,?,?,?,?,?)",
            (REF, "reclamation" if alerte else "reglage", texte, "test", now, alerte, obsolete),
        )
    conn.commit()
    al = pm.alertes_planning(conn, [REF, "9999/0001", None])
    cn = pm.compte_notes(conn, [REF])
check("une seule alerte en vigueur", len(al.get(REF, [])), 1)
check("note perimee absente du planning",
      [n["texte"] for n in al.get(REF, [])], ["Reclamation enroulement : verifier le sens"])
check("libelle du type reclamation", al[REF][0]["type_label"], "Reclamation client")
check("reference sans note absente", "9999/0001" in al, False)
check("compte des notes en vigueur", cn.get(REF), {"notes": avant + 2, "alertes": 1})
check("aucune reference : rien", pm.alertes_planning(None, []), {})

from app.routers import planning as planning_router
slots = [{"entry_id": 1, "ref_produit_norm": REF, "statut": "attente"},
         {"entry_id": 2, "ref_produit_norm": REF, "statut": "termine"},
         {"entry_id": 3, "ref_produit_norm": None, "statut": "attente"}]
with dbmod.get_db() as conn:
    planning_router._enrichir_alertes_produit(conn, slots)
check("dossier a produire : alerte posee", len(slots[0].get("alertes_produit") or []), 1)
check("dossier termine : pas d'alerte", "alertes_produit" in slots[1], False)
check("dossier sans reference : pas d'alerte", "alertes_produit" in slots[2], False)

print("--- normalisation de reference ---")
check("variante machine ignoree", pm._norm("1013/0068 - COHESIO 2 - L570"), "1013/0068")
check("tiret tolere", pm._norm("1315-0004"), "1315/0004")
check("chaine non conforme", pm._norm("sans reference"), None)

print()
if FAIL:
    print(f"{len(FAIL)} echec(s) : " + ", ".join(FAIL))
    sys.exit(1)
print("Tous les controles passent.")
