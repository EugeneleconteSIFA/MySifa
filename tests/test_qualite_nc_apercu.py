"""
Aperçu d'une pièce jointe de NC (`/api/qualite/nc/{id}/fichiers/{fid}/apercu`).

- PDF : rendu tel quel ;
- email .eml, Word, texte : mis en PDF (même rendu que les annexes imprimées) ;
- format non lisible : 415 avec un message, jamais de HTML déposé servi tel quel ;
- un fichier d'une autre NC : 404.

Lancer : python3 tests/test_qualite_nc_apercu.py
"""

import io
import os
import sys
import tempfile
from email.message import EmailMessage
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

_TMP = tempfile.mkdtemp(prefix="mysifa_nc_apercu_")
os.environ["DB_PATH"] = os.path.join(_TMP, "test.db")

import database  # noqa: E402,F401  — toujours avant tout app.* (cf. CLAUDE.md)

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402
from pypdf import PdfReader  # noqa: E402
from reportlab.pdfgen import canvas  # noqa: E402

import app.routers.qualite as rq  # noqa: E402
from database import get_db  # noqa: E402

ECHECS = []


def check(label, obtenu, attendu=True):
    ok = obtenu == attendu
    print(("ok   " if ok else "KO   ") + label.ljust(64)
          + ("" if ok else f"{obtenu!r}   attendu {attendu!r}"))
    if not ok:
        ECHECS.append(label)


def image(taille=(800, 600), couleur=(200, 30, 30), fmt="JPEG"):
    b = io.BytesIO()
    Image.new("RGB", taille, couleur).save(b, fmt)
    return b.getvalue()


def pdf(pages, texte):
    b = io.BytesIO()
    c = canvas.Canvas(b)
    for i in range(pages):
        c.drawString(100, 700, f"{texte} page {i + 1}")
        c.showPage()
    c.save()
    return b.getvalue()


def eml():
    m = EmailMessage()
    m["From"] = "Marc Client <marc@client.test>"
    m["To"] = "qualite@exemple.test"
    m["Subject"] = "Reclamation lot 4521"
    m["Date"] = "Tue, 01 Dec 2026 09:12:00 +0100"
    m.set_content("Bonjour,\n\nLes etiquettes du lot 4521 se decollent.\n\nCordialement")
    m.add_attachment(image((1200, 900)), maintype="image", subtype="jpeg", filename="constat.jpg")
    m.add_attachment(image((40, 40)), maintype="image", subtype="png", filename="logo_signature.png")
    m.add_attachment(pdf(1, "Rapport client"), maintype="application", subtype="pdf", filename="rapport.pdf")
    return bytes(m)


def docx():
    import docx as d
    doc = d.Document()
    doc.add_paragraph("Compte rendu d'analyse labo")
    b = io.BytesIO()
    doc.save(b)
    return b.getvalue()


with get_db() as conn:
    conn.execute(
        "INSERT INTO users (id, nom, email, password_hash, role, actif, created_at) VALUES (?,?,?,?,?,1,?)",
        (9102, "Jeanne Qualité", "jeanne@exemple.test", "x", "administration", "2026-12-01T08:00:00"),
    )
    conn.commit()

rq.get_current_user = lambda request: {"id": 9102, "email": "jeanne@exemple.test",
                                       "nom": "Jeanne Qualité", "role": "administration"}
rq.QUALITE_UPLOAD_DIR = os.path.join(_TMP, "qualite")
os.makedirs(rq.QUALITE_UPLOAD_DIR, exist_ok=True)

app = FastAPI()
app.include_router(rq.router)
c = TestClient(app)

nid = c.post("/api/qualite/nc", json={"client_fournisseur": "CLIENT TEST", "description": "Décollement",
                                      "type_nc": "client"}).json()["id"]


def joindre(nom, data, mime, suivi=None):
    r = c.post(f"/api/qualite/nc/{nid}/fichiers", files={"file": (nom, data, mime)},
               data={"suivi_id": str(suivi)} if suivi else {})
    assert r.status_code == 200, r.text



def id_de(nom):
    return next(f["id"] for f in c.get(f"/api/qualite/nc/{nid}/fichiers").json() if f["original_name"] == nom)


def texte(r):
    return "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(r.content)).pages)


bl = pdf(2, "Bon de livraison")
joindre("bon_livraison.pdf", bl, "application/pdf")
joindre("plainte.eml", eml(), "message/rfc822")
joindre("analyse.docx", docx(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
joindre("note.txt", "Constat quai : 3 palettes".encode(), "text/plain")
joindre("page.html", b"<script>alert(1)</script><p>Bonjour</p>", "text/html")
joindre("archive.zip", b"PK\x03\x04rien", "application/zip")

r = c.get(f"/api/qualite/nc/{nid}/fichiers/{id_de('bon_livraison.pdf')}/apercu")
check("PDF : rendu tel quel", (r.status_code, r.content == bl), (200, True))

r = c.get(f"/api/qualite/nc/{nid}/fichiers/{id_de('plainte.eml')}/apercu")
check("email : PDF", (r.status_code, r.headers.get("content-type")), (200, "application/pdf"))
t = texte(r)
check("email : objet et corps", "Reclamation lot 4521" in t and "se decollent" in t)
check("email : PDF joint repris", "Rapport client page 1" in t)

r = c.get(f"/api/qualite/nc/{nid}/fichiers/{id_de('analyse.docx')}/apercu")
check("Word : texte", r.status_code == 200 and "Compte rendu d'analyse labo" in texte(r))

r = c.get(f"/api/qualite/nc/{nid}/fichiers/{id_de('note.txt')}/apercu")
check("texte : lu", r.status_code == 200 and "Constat quai" in texte(r))

r = c.get(f"/api/qualite/nc/{nid}/fichiers/{id_de('page.html')}/apercu")
check("HTML : servi en PDF, jamais en HTML", (r.status_code, r.headers.get("content-type")), (200, "application/pdf"))

r = c.get(f"/api/qualite/nc/{nid}/fichiers/{id_de('archive.zip')}/apercu")
check("format non lisible : 415", r.status_code, 415)
check("message actionnable", "téléchargez" in r.json().get("detail", ""))

autre = c.post("/api/qualite/nc", json={"client_fournisseur": "AUTRE", "description": "x", "type_nc": "client"}).json()["id"]
r = c.get(f"/api/qualite/nc/{autre}/fichiers/{id_de('note.txt')}/apercu")
check("fichier d'une autre NC : 404", r.status_code, 404)

print()
if ECHECS:
    print(f"{len(ECHECS)} échec(s)")
    sys.exit(1)
print("Tous les contrôles passent.")
