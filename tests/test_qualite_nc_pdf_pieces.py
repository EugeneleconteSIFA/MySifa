"""
Fiche NC imprimée avec ses pièces jointes (`/api/qualite/nc/{id}/pdf?pieces=1`,
app/services/nc_pdf_annexes.py).

Ce que ce test verrouille :

- sans `pieces`, la fiche seule (comportement historique) ;
- avec `pieces=1`, la fiche puis une annexe par pièce : photo, PDF (pages
  d'origine), email .eml (en-tête, corps, puis ses propres pièces : photo et
  PDF ; le logo de signature n'est pas imprimé), Word (texte) ;
- les pièces d'une étape passent après celles de la NC ;
- un format non imprimable est listé « Non imprimé » dans la fiche, sans page.

Lancer : python3 tests/test_qualite_nc_pdf_pieces.py
"""

import io
import os
import sys
import tempfile
from email.message import EmailMessage
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

_TMP = tempfile.mkdtemp(prefix="mysifa_nc_pdf_")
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
        (9101, "Jeanne Qualité", "jeanne@exemple.test", "x", "administration", "2026-12-01T08:00:00"),
    )
    conn.commit()

rq.get_current_user = lambda request: {"id": 9101, "email": "jeanne@exemple.test",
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


joindre("photo_defaut.jpg", image(), "image/jpeg")
joindre("bon_livraison.pdf", pdf(2, "Bon de livraison"), "application/pdf")
joindre("archive.zip", b"PK\x03\x04rien", "application/zip")
r = c.post(f"/api/qualite/nc/{nid}/suivis", json={"texte": "Plainte reçue", "date_action": "2026-12-02"})
sid = r.json().get("suivi_cree_id")
check("étape créée", bool(sid))
joindre("plainte.eml", eml(), "message/rfc822", sid)
joindre("analyse.docx", docx(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document", sid)

seul = c.get(f"/api/qualite/nc/{nid}/pdf")
check("fiche seule : 200", seul.status_code, 200)
n_seul = len(PdfReader(io.BytesIO(seul.content)).pages)

r = c.get(f"/api/qualite/nc/{nid}/pdf?pieces=1")
if os.getenv("NC_PDF_SORTIE"): open(os.getenv("NC_PDF_SORTIE"), "wb").write(r.content)
check("fiche + pièces : 200", r.status_code, 200)
lecteur = PdfReader(io.BytesIO(r.content))
textes = [(p.extract_text() or "") for p in lecteur.pages]
tout = "\n".join(textes)

check("plus de pages qu'avec la fiche seule", len(lecteur.pages) > n_seul)
check("sommaire : Annexe 1 dans la fiche", "Annexe 1" in tout)
check("zip listé non imprimé", "archive.zip" in tout and "Non imprimé" in tout)
check("zip sans annexe", not any("ANNEXE" in t and "archive.zip" in t for t in textes))
check("pages du PDF joint reprises", "Bon de livraison page 2" in tout)
check("email : objet imprimé", "Reclamation lot 4521" in tout)
check("email : corps imprimé", "se decollent" in tout)
check("email : PDF joint repris", "Rapport client page 1" in tout)
check("email : photo jointe légendée", "constat.jpg" in tout)
check("Word : texte imprimé", "Compte rendu d'analyse labo" in tout)
check("rattachement à l'étape", "Étape du 02/12/2026" in tout)

# Ordre : pièces de la NC avant celles de l'étape.
i_bl = next(i for i, t in enumerate(textes) if "Bon de livraison page 1" in t)
i_mail = next(i for i, t in enumerate(textes) if "Reclamation lot 4521" in t and "ANNEXE" in t)
check("pièces de la NC avant celles de l'étape", i_bl < i_mail)

# Logo de signature : pas d'image imprimée pour lui (taille sous le seuil).
from app.services.nc_pdf_annexes import _image_flux  # noqa: E402
check("logo de signature ignoré", _image_flux(image((40, 40), fmt="PNG"), 100, 100), None)

print()
if ECHECS:
    print(f"{len(ECHECS)} échec(s)")
    sys.exit(1)
print("Tous les contrôles passent.")
