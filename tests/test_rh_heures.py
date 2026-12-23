"""
Planning RH › Heures : import, corrections, récupération et exports.

Lancer : python3 tests/test_rh_heures.py

Cas de contrôle : feuille de la pointeuse de décembre 2026 (un salarié, badge
11), avec ses trois pointages du 10/12 que le logiciel comptait 0h08.
"""
import asyncio
import io
import json
import os
import re
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="mysifa_rh_heures_test_")
os.environ["DB_PATH"] = os.path.join(_tmp, "test.db")
os.environ["ERP_MIRROR_DB"] = os.path.join(_tmp, "erp_mirror.db")
RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

import database  # noqa: E402,F401  (shim d'abord, voir CLAUDE.md)
from database import get_db  # noqa: E402
from fastapi import HTTPException  # noqa: E402
from openpyxl import Workbook, load_workbook  # noqa: E402
from app.routers import planning_rh, planning_rh_heures as rh  # noqa: E402
from app.services import rh_heures_donnees as donnees  # noqa: E402
from app.services.rh_heures_donnees import noms_salarie  # noqa: E402
from app.services.rh_pointeuse_import import FichierIllisible, lire_pointages  # noqa: E402

KO = []


def check(nom, obtenu, attendu):
    ok = obtenu == attendu
    print(("OK   " if ok else "ECHEC") + f" {nom}" + ("" if ok else f" : obtenu {obtenu!r}, attendu {attendu!r}"))
    if not ok:
        KO.append(nom)


class DateFigee(date):
    @classmethod
    def today(cls):
        return cls(2027, 1, 11)


donnees.date = DateFigee
_maintenant_figee = ["2027-01-11T08:00:00"]
rh._maintenant = lambda: _maintenant_figee[0]


class Req:
    client = None

    def __init__(self, body=None):
        self._b = body

    async def json(self):
        return self._b


class Fichier:
    def __init__(self, nom, contenu):
        self.filename, self._c = nom, contenu

    async def read(self, n=-1):
        return self._c


def appel(f, *a, **k):
    try:
        r = f(*a, **k)
        return 200, (asyncio.run(r) if asyncio.iscoroutine(r) else r)
    except HTTPException as e:
        return e.status_code, e.detail


with get_db() as c:
    now = datetime.now().isoformat()

    def compte(nom, role="fabrication"):
        return c.execute("INSERT INTO users (email,nom,password_hash,role,actif,created_at) VALUES (?,?,'x',?,1,?)",
                         (nom.replace(" ", ".").lower() + "@heures.local", nom, role, now)).lastrowid
    JO, LOG, RESP = compte("Jonathan Testeur"), compte("Lea Logistique", "logistique"), compte("Chef Heures", "direction")
    mid = c.execute("INSERT INTO machines (nom, code, actif) VALUES ('Machine Heures', 'MH', 1)").lastrowid
    c.execute("DELETE FROM rh_machine_config")
    c.execute("""INSERT INTO rh_machine_config (machine_id, matin_debut, matin_fin, aprem_debut, aprem_fin,
                   matin_debut_ven, matin_fin_ven, aprem_debut_ven, aprem_fin_ven)
                 VALUES (?, '05:25','13:00','13:00','20:30','06:40','13:00','13:00','19:20')""", (mid,))
    for sem, cr in (("2026-W49", "aprem"), ("2026-W50", "matin"), ("2026-W51", "aprem"), ("2026-W52", "matin")):
        c.execute("""INSERT INTO rh_planning_postes (user_id, semaine, machine_id, poste, creneau, jours)
                     VALUES (?,?,?,'conducteur',?,31)""", (JO, sem, mid, cr))
    c.execute("""INSERT INTO rh_planning_postes (user_id, semaine, poste, creneau, jours)
                 VALUES (?,'2026-W50','logistique','journee',31)""", (LOG,))
    c.execute("""INSERT INTO rh_conges (user_id,date_debut,date_fin,nb_jours,type_conge,statut)
                 VALUES (?,'2026-12-28','2026-12-31',4,'CP','valide')""", (JO,))
    c.commit()

EDITEUR = {"id": RESP, "nom": "Chef Heures", "email": "x", "role": "direction"}
rh._require_hr_edit = rh._require_hr_view = lambda request: dict(EDITEUR)

# ── Lecture du fichier ───────────────────────────────────────────
CSV = """Badge;Nom;Date;Entrée;Sortie;Entrée 2;Total
11;TESTEUR JONATHAN 2;01/12/26;12:43;20:35;;7:52
11;TESTEUR JONATHAN 2;02/12/26;5:12;13:00;;7:48
11;TESTEUR JONATHAN 2;03/12/26;12:43;20:35;;7:52
11;TESTEUR JONATHAN 2;04/12/26;7:48;15:03;;7:15
11;TESTEUR JONATHAN 2;07/12/26;7:31;15:11;;7:40
11;TESTEUR JONATHAN 2;08/12/26;4:48;13:11;;8:23
11;TESTEUR JONATHAN 2;09/12/26;3:50;11:45;;7:55
11;TESTEUR JONATHAN 2;10/12/26;5:02;5:10;13:28;0:08
11;TESTEUR JONATHAN 2;11/12/26;5:08;12:21;;7:13
11;TESTEUR JONATHAN 2;12/12/26;3:58;12:00;;8:02
11;TESTEUR JONATHAN 2;14/12/26;12:53;20:35;;7:42
11;TESTEUR JONATHAN 2;15/12/26;12:47;18:00;;5:13
11;TESTEUR JONATHAN 2;16/12/26;12:44;20:35;;7:51
11;TESTEUR JONATHAN 2;17/12/26;12:50;20:40;;7:50
11;TESTEUR JONATHAN 2;18/12/26;7:46;15:13;;7:27
11;TESTEUR JONATHAN 2;21/12/26;7:20;14:58;;7:38
11;TESTEUR JONATHAN 2;22/12/26;5:19;;;
99;INCONNU PAUL;22/12/26;8:00;16:00;;8:00
""".encode("cp1252")
lus = lire_pointages("export.csv", CSV)
check("CSV : pointages lus, total ignoré", len(lus), 36)
check("CSV : trois pointages le 10/12", [p["horodatage"][11:] for p in lus if "2026-12-10" in p["horodatage"]],
      ["05:02", "05:10", "13:28"])
wb = Workbook()
wb.active.append(["Matricule", "Nom", "Prénom", "Date et heure"])
wb.active.append([7, "DUPONT", "Eva", datetime(2026, 12, 1, 5, 24, 30)])
b = io.BytesIO()
wb.save(b)
check("Excel : une ligne par pointage", lire_pointages("x.xlsx", b.getvalue()),
      [{"badge": "7", "nom": "DUPONT Eva", "horodatage": "2026-12-01T05:24"}])
for nom, contenu in (("x.pdf", b"%PDF-1.4 vide"), ("x.docx", b"PK"), ("x.csv", b"a;b\n1;2\n")):
    try:
        lire_pointages(nom, contenu)
        check(f"{nom} refusé", False, True)
    except FichierIllisible:
        check(f"{nom} refusé avec un message", True, True)



def pdf_pointeuse():
    """Même disposition que l'édition du logiciel ; un salarié coupé par un saut de page."""
    from reportlab.pdfgen import canvas
    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=(842, 595))

    def l(y, gauche, droite=""):
        c.drawString(15, y, gauche)
        c.drawString(780, y, droite)
    l(565, 'Pointages "origine" + "retenu" , date à date')
    c.drawString(540, 565, "Du 01/12/2026 au 31/12/2026")
    l(540, "11 TESTEUR JONATHAN 2")
    l(520, "Jeudi 5:02 5:10 13:28")
    l(508, "10/12/26 5:02 5:10 13:28", "0:08")
    l(490, "Vendredi 8:52 16:26")
    l(478, "11/12/26 8:52 13:00 13:27", "4:08")
    c.drawString(770, 478, "*")
    l(20, "Édition en heures et minutes", "1/2")
    c.showPage()
    l(565, "Lundi 8:28 17:06")
    l(553, "14/12/26 8:28 13:00 14:00 17:06", "7:38")
    l(535, "Mardi 5:18 5:20 13:01")
    l(523, "15/12/26 5:18 13:01", "7:43")
    c.drawString(500, 500, "11 TESTEUR JONATHAN 2")
    c.drawString(780, 500, "19:37")
    l(480, "4697 AUTRE LAURA")
    l(460, "Mercredi 7:51")
    l(448, "16/12/26 7:51")
    c.save()
    return b.getvalue()


lu_pdf = {}
for p in lire_pointages("pointage.pdf", pdf_pointeuse()):
    lu_pdf.setdefault((p["badge"], p["nom"], p["horodatage"][8:10]), []).append(p["horodatage"][11:])
check("PDF : origine, retenu corrigé, saut de page", lu_pdf, {
    ("11", "TESTEUR JONATHAN 2", "10"): ["05:02", "05:10", "13:28"],
    ("11", "TESTEUR JONATHAN 2", "11"): ["08:52", "13:00", "13:27", "16:26"],
    ("11", "TESTEUR JONATHAN 2", "14"): ["08:28", "13:00", "14:00", "17:06"],
    ("11", "TESTEUR JONATHAN 2", "15"): ["05:18", "13:01"],
    ("4697", "AUTRE LAURA", "16"): ["07:51"]})

st, bilan = appel(rh.importer, Req(), Fichier("export.csv", CSV))
check("import : nouveaux pointages", (st, bilan["nb_nouveaux"]), (200, 36))
st, bilan = appel(rh.importer, Req(), Fichier("export.csv", CSV))
check("réimport : aucun doublon", bilan["nb_nouveaux"], 0)
with get_db() as c:
    check("badge relié au compte par le nom", c.execute(
        "SELECT user_id FROM rh_pointeuse_badges WHERE badge='11'").fetchone()[0], JO)

# ── Mois de décembre ─────────────────────────────────────────────


def fiche(mois="2026-12", uid=None):
    return appel(rh.detail, uid or JO, Req(), mois)[1]


def jour(d, ds):
    return next(j for s in d["semaines"] for j in s["jours"] if j["jour"] == ds)


def corriger(**k):
    return appel(rh.corriger, Req({"user_id": JO, **k}))


d = fiche()
check("01/12 : 12h43–20h35 ramené à 13h–20h30", (jour(d, "2026-12-01")["travail"], jour(d, "2026-12-01")["a_verifier"]), (430, False))
check("10/12 : 5h02–13h28, pas 0h08", (jour(d, "2026-12-10")["travail"], jour(d, "2026-12-10")["a_verifier"]), (463, True))
check("21/12 : horaire journée proposé", "journée" in " ".join(jour(d, "2026-12-21")["motifs"]), True)
check("22/12 : pointage manquant", jour(d, "2026-12-22")["motifs"], ["Pointage manquant"])
check("23/12 : au-delà du relevé, pas d'anomalie", jour(d, "2026-12-23")["a_verifier"], False)
check("30/11 : avant le premier relevé, pas d'anomalie", jour(d, "2026-11-30")["a_verifier"], False)
check("semaine 53 affichée mais comptée en janvier", [(s["numero"], s["comptee"]) for s in d["semaines"]][-1], (53, False))
check("CP du mois : 4 jours à leur date", d["absences"], {"CP": 4.0})
check("salarié sans badge : pas d'anomalie", next(
    s for s in appel(rh.recap, Req(), "2026-12")[1]["salaries"] if s["user_id"] == LOG)["a_verifier"], 0)

# Atelier seulement : un compte de bureau, badge relié, n'est pas suivi.
with get_db() as c:
    BUR = compte("Bureau Anne", "administration")
    ANC = c.execute("INSERT INTO users (email,nom,password_hash,role,actif,created_at) VALUES ('anc@heures.local','Ancien Compte','x','fabrication',0,?)", (now,)).lastrowid
    c.execute("UPDATE rh_pointeuse_badges SET user_id=? WHERE badge='99'", (BUR,))
    c.execute("INSERT INTO rh_pointeuse_badges (badge, nom_pointeuse, user_id) VALUES ('98','ANCIEN COMPTE',?)", (ANC,))
    c.execute("INSERT INTO rh_pointages (badge, horodatage) VALUES ('98','2026-12-01T08:00')")
    c.commit()
check("atelier seulement", sorted(s["user_id"] for s in appel(rh.recap, Req(), "2026-12")[1]["salaries"]), sorted([JO, LOG]))
check("bureau : pas de détail", appel(rh.detail, BUR, Req(), "2026-12")[0], 404)

# Un horaire du jour identique au prévu fixe bien les heures retenues.
_, r10 = corriger(jour="2026-12-10", nature="horaire", debut="5:25", fin="13:00", pause=20, motif="Horaire normal")
j = jour(fiche(), "2026-12-10")
check("horaire du jour 5h25–13h : retenu tel quel", (j["debut"], j["fin"], j["travail"], j["a_verifier"]), ("5:25", "13:00", 435, False))
appel(rh.annuler_correction, r10["id"], Req())

# Samedi 12/12 : 8h sup dont 1h de nuit.
check("correction sans motif refusée", corriger(jour="2026-12-12", nature="horaire", debut="4:00", fin="12:00", pause=0)[0], 400)
corriger(jour="2026-12-12", nature="horaire", debut="4:00", fin="12:00", pause=0, motif="Horaire du samedi")
j = jour(fiche(), "2026-12-12")
check("12/12 : 8h sup dont 1h de nuit", (j["travail"], j["hs"], j["nuit"], j["a_verifier"]), (480, 480, 60, False))
corriger(jour="2026-12-09", nature="horaire", debut="4:00", fin="11:30", pause=20, motif="Horaire décalé")
j = jour(fiche(), "2026-12-09")
check("09/12 : 4h–11h30, 1h de nuit", (j["debut"], j["fin"], j["nuit"]), ("4:00", "11:30", 60))
check("nuit du mois : 2h (09/12 et 12/12), l'arrivée de 4h48 ne compte pas", fiche()["nuit"], 120)

# Vérification : tombe si le pointage change ensuite.
corriger(jour="2026-12-22", nature="verifie")
check("22/12 vérifié", jour(fiche(), "2026-12-22")["a_verifier"], False)
appel(rh.importer, Req(), Fichier("suite.csv", b"Badge;Nom;Date;Heure\n11;TESTEUR JONATHAN 2;22/12/2026;13:01\n"))
j = jour(fiche(), "2026-12-22")
check("22/12 complété par un import : recalculé", (j["travail"], j["verifie"]), (435, False))

# Correction tracée, remplacée, annulée.
corriger(jour="2026-12-22", nature="pointage", debut="5:25", fin="12:00", motif="Départ autorisé")
_, r = corriger(jour="2026-12-22", nature="pointage", debut="5:25", fin="12:30", motif="Heure confirmée")
check("correction : la dernière compte", jour(fiche(), "2026-12-22")["travail"], 405)
appel(rh.annuler_correction, r["id"], Req())
d = fiche()
check("correction annulée : retour aux pointages", jour(d, "2026-12-22")["travail"], 435)
h22 = [x for x in d["historique"] if x["jour"] == "2026-12-22" and x["nature"] == "pointage"]
check("historique : qui, pourquoi, ancienne valeur", (len(h22), h22[0]["cree_par"], h22[0]["motif"], h22[0]["ancienne"]),
      (2, "Chef Heures", "Heure confirmée", "5:19,13:01"))
with get_db() as c:
    check("pointages bruts intacts", c.execute(
        "SELECT COUNT(*) FROM rh_pointages WHERE badge='11' AND horodatage LIKE '2026-12-22%'").fetchone()[0], 2)

# ── Récupération ─────────────────────────────────────────────────
avant = fiche()
appel(rh.ajouter_recup, Req({"user_ids": [JO], "jour": "2026-12-15", "sens": "du", "heures": "2,5", "motif": "Fin à 18h"}))
d = fiche()
check("2,5h dues : solde et alerte, heures sup inchangées", (d["solde"], d["hs1"], d["hs2"]), (150, avant["hs1"], avant["hs2"]))
check("propositions dans la limite du solde", sum(p["minutes"] for p in d["recup"]["propositions"]), 150)
check("créneau changé : pas de récupération proposée",
      [p["jour"] for p in d["recup"]["propositions"] if p["jour"] in ("2026-12-02", "2026-12-04")], [])
appel(rh.ajouter_recup, Req({"user_id": JO, "jour": "2026-12-12", "sens": "fait", "minutes": 150}))
d = fiche()
check("récup validée : solde nul, 2h30 de moins en heures sup",
      (d["solde"], avant["hs1"] + avant["hs2"] - d["hs1"] - d["hs2"]), (0, 150))
check("solde nul en janvier aussi", fiche("2027-01")["solde"], 0)

# ── Fiche individuelle : les formules, recalculées ici ───────────


def evaluer(ws, ref, vus=None):
    """Mini-évaluateur : SUM, COUNTIF, MIN, MAX, + - *."""
    v = ws[ref.replace("$", "")].value
    if not (isinstance(v, str) and v.startswith("=")):
        return v

    def plage(a, b):
        a, b = a.replace("$", ""), b.replace("$", "")
        return [evaluer(ws, f"{a[0]}{n}") for n in range(int(a[1:]), int(b[1:]) + 1)]
    e = v[1:]
    e = re.sub(r'COUNTIF\((\$?[A-Z]\$?\d+):(\$?[A-Z]\$?\d+),"([^"]+)"\)',
               lambda m: str(sum(x == m[3] for x in plage(m[1], m[2]))), e)
    e = re.sub(r"SUM\(([A-Z]\d+):([A-Z]\d+)\)",
               lambda m: str(sum(x for x in plage(m[1], m[2]) if isinstance(x, (int, float)))), e)
    e = re.sub(r"\b[A-Z]\d+\b", lambda m: str(evaluer(ws, m[0]) or 0), e)
    return round(eval(e.replace("MIN", "min").replace("MAX", "max")), 2)


def ligne(ws, col, texte):
    return next(n for n in range(1, 60) if ws[f"{col}{n}"].value == texte)


d = fiche()
xls = load_workbook(io.BytesIO(appel(rh.exporter_fiches, Req(), "2026-12", JO)[1].body))
ws = xls.worksheets[0]
check("fiche : onglet, nom, prénom, date", (xls.sheetnames, ws["F2"].value, ws["G2"].value, ws["C2"].value.date()),
      (["TESTEUR Jonathan"], "TESTEUR", "JONATHAN", date(2026, 12, 31)))
check("fiche : signature et visa vides", (ws["F4"].value, ws["F7"].value), (None, None))
check("fiche : tous les jours du mois", [ws[f"B{n}"].value for n in range(9, 60) if isinstance(ws[f"B{n}"].value, int)], list(range(1, 32)))
check("fiche : lignes de semaine", [ws[f"B{n}"].value for n in range(9, 60) if str(ws[f"B{n}"].value).startswith("SEM")],
      [f"SEMAINE {n}" for n in range(49, 54)])
check("fiche : CP notés du 28 au 31", [ws[f"C{ligne(ws, 'B', x)}"].value for x in (28, 29, 30, 31)], ["CP"] * 4)
g = {ws[f"F{n}"].value: f"G{n}" for n in range(14, 24)}
check("fiche : 10 rubriques", len(g), 10)
check("fiche : HS 25 % et 50 % = calcul de l'écran", (evaluer(ws, g["HS à 25 % à payer"]), evaluer(ws, g["HS à 50 % à payer"])),
      (round(d["hs1"] / 60, 2), round(d["hs2"] / 60, 2)))
check("fiche : 4 CP comptés par formule", evaluer(ws, g["Congé payé"]), 4)
lu = load_workbook(io.BytesIO(appel(rh.exporter_fiches, Req(), "2026-12", JO)[1].body), data_only=True).worksheets[0]
formules = [c.coordinate for l in ws.iter_rows() for c in l if isinstance(c.value, str) and c.value.startswith("=")]
check("fiche : résultat inscrit = résultat de chaque formule",
      [x for x in formules if abs((lu[x].value or 0) - evaluer(ws, x)) > 0.01], [])
check("fiche : formules présentes", len(formules), 20)
ws[f"C{ligne(ws, 'B', 3)}"].value = 9
ws[f"C{ligne(ws, 'B', 31)}"].value = "MAL"
check("fiche corrigée à la main : tout suit",
      (round(evaluer(ws, g["HS à 25 % à payer"]) - d["hs1"] / 60, 2) > 0, evaluer(ws, g["Congé payé"]), evaluer(ws, g["Absence maladie"])),
      (True, 3, 1))
check("fiche : A4 portrait, une page", (ws.page_setup.paperSize, ws.page_setup.orientation, ws.page_setup.fitToHeight), (9, "portrait", 1))
ws1 = load_workbook(io.BytesIO(appel(rh.exporter_fiches, Req(), "2027-01", JO)[1].body)).worksheets[0]
check("janvier : report des jours de décembre", ws1["B9"].value, "Report 28-31/12")
st, rep = appel(rh.exporter_fiches, Req(), "2026-12")
check("fiches de tous : un onglet par salarié", len(load_workbook(io.BytesIO(rep.body)).sheetnames), 2)

# ── Fiches en PDF ────────────────────────────────────────────────
import pdfplumber  # noqa: E402
st, rep = appel(rh.exporter_fiches, Req(), "2026-12", None, "pdf")
if os.environ.get("RH_PDF_SORTIE"):
    open(os.environ["RH_PDF_SORTIE"], "wb").write(rep.body)
check("PDF : type et nom", (rep.media_type, "fiches_heures_2026-12.pdf" in rep.headers["content-disposition"]), ("application/pdf", True))
xl = load_workbook(io.BytesIO(appel(rh.exporter_fiches, Req(), "2026-12")[1].body), data_only=True)
with pdfplumber.open(io.BytesIO(rep.body)) as doc:
    pages = [p.extract_text() for p in doc.pages]
check("PDF : une page par salarié, dans l'ordre d'Excel",
      [w["F2"].value in t and w["G2"].value in t for w, t in zip(xl.worksheets, pages)] + [len(pages)], [True, True, 2])
manquants = []
for w, t in zip(xl.worksheets, pages):
    for n in range(14, 24):
        v = w[f"G{n}"].value or 0
        attendu = "" if round(v, 2) == 0 else (f"{v:g} j" if '" j"' in w[f"G{n}"].number_format else f"{v:.2f} h").replace(".", ",")
        if f"{w[f'F{n}'].value} {attendu}".strip() not in t:
            manquants.append((w.title, w[f"F{n}"].value, attendu))
check("PDF : mêmes totaux que l'Excel", manquants, [])
check("format inconnu refusé", appel(rh.exporter_fiches, Req(), "2026-12", None, "doc")[0], 400)

# ── Récapitulatif ────────────────────────────────────────────────
rc = load_workbook(io.BytesIO(appel(rh.exporter_recap, Req(), "2026-12")[1].body))
check("récap : une ligne par salarié, détail joint", (rc.worksheets[0].max_row, rc.sheetnames[1]), (3, "Détail"))
check("récap : taux de nuit signalé manquant", "taux à saisir" in rc.worksheets[0]["F1"].value, True)
appel(rh.ecrire_reglages, Req({"reglages": {"taux_nuit_pct": 20, "taux2_pct": "50"}}))
rc = load_workbook(io.BytesIO(appel(rh.exporter_recap, Req(), "2026-12")[1].body))
check("récap : taux de nuit saisi", rc.worksheets[0]["F1"].value, "Nuit (h) à 20 %")
check("réglage hors bornes refusé", appel(rh.ecrire_reglages, Req({"reglages": {"seuil1_h": 90}}))[0], 400)
check("second seuil sous le premier refusé", appel(rh.ecrire_reglages, Req({"reglages": {"seuil2_h": 30}}))[0], 400)

# ── Horaire propre à un salarié ──────────────────────────────────
appel(rh.ajouter_horaire, Req({"user_id": LOG, "libelle": "journée continue", "debut": "8:00", "fin": "16:00",
                               "pause_min": 20, "date_effet": "2026-12-01"}))
appel(rh.importer, Req(), Fichier("log.csv", "Badge;Nom;Date;Heure\n".encode() + b"".join(
    f"12;LOGISTIQUE LEA;{n:02d}/12/2026;{t}\n".encode() for n in range(7, 12) for t in ("7:55", "16:05"))))
s50 = next(s for s in fiche(uid=LOG)["semaines"] if s["numero"] == 50)
check("journée continue : 38h20, 3h20 sup", (s50["travail"], s50["hs1"]), (2300, 200))

# ── Droits ───────────────────────────────────────────────────────
import importlib  # noqa: E402
importlib.reload(rh)
planning_rh.get_current_user = lambda request: {"id": 1, "role": "fabrication", "email": "f@x"}
check("fabrication : lecture refusée", appel(rh.recap, Req(), "2026-12")[0], 403)
check("fabrication : fiches refusées", appel(rh.exporter_fiches, Req(), "2026-12")[0], 403)

check("nom et prénom : ordre selon la pointeuse", noms_salarie("Jonathan Testeur", "TESTEUR JONATHAN 2"), ("TESTEUR", "Jonathan"))
check("nom et prénom : nom en tête du compte", noms_salarie("Durand Paul", "DURAND PAUL"), ("DURAND", "Paul"))
check("nom et prénom : majuscules", noms_salarie("MARTIN Alex"), ("MARTIN", "Alex"))

print()
if KO:
    print(f"{len(KO)} échec(s)")
    sys.exit(1)
print("Tous les tests passent.")
