"""
Plainte client lue par l'IA pour préremplir une NC (app/services/qualite_nc_ia.py).

Ce que ce test verrouille, sans appeler le modèle :

- un .eml est lu avec ses en-têtes et son corps HTML, et ses pièces jointes
  (texte, image) partent au modèle comme des fichiers déposés ;
- le texte collé seul suffit ; rien de lisible = erreur claire, pas d'appel ;
- un .msg Outlook est lu sans dépendance (objet et corps) ;
- la réponse est nettoyée : date mal formée écartée, origine et gravité hors
  liste ramenées au défaut, aucun champ inventé ;
- l'endpoint n'écrit rien en base et transmet les clients déjà connus.

Lancer : python3 tests/test_qualite_nc_plainte.py
"""

import os
import sys
import tempfile
from email.message import EmailMessage
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

_TMP = tempfile.mkdtemp(prefix="mysifa_nc_plainte_")
os.environ["DB_PATH"] = os.path.join(_TMP, "test.db")

import database  # noqa: E402,F401  — toujours avant tout app.* (cf. CLAUDE.md)

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.routers.qualite as rq  # noqa: E402
from app.services import qualite_nc_ia as ia  # noqa: E402
from database import get_db  # noqa: E402

ECHECS = []


def check(label, obtenu, attendu=True):
    ok = obtenu == attendu
    print(("ok   " if ok else "KO   ") + label.ljust(64)
          + ("" if ok else f"{obtenu!r}   attendu {attendu!r}"))
    if not ok:
        ECHECS.append(label)


VU = {}


def faux_modele(reponse):
    def appel(blocs):
        VU["blocs"] = blocs
        VU["texte"] = "\n".join(b.get("text", "") for b in blocs if b.get("type") == "text")
        return reponse
    return appel


# .eml : corps HTML + pièce jointe texte + photo
m = EmailMessage()
m["From"] = "Marie Martin <m.martin@idlogistics.test>"
m["To"] = "qualite@sifa.test"
m["Subject"] = "Réclamation commande 9929808"
m["Date"] = "Mon, 30 Nov 2026 09:12:00 +0100"
m.set_content("texte brut")
m.add_alternative("<p>Bonjour,<br>Doublons de numérotation sur la réf <b>351/0075</b>.</p>", subtype="html")
m.add_attachment(b"Lot 12 : 4 rouleaux concernes", maintype="text", subtype="plain", filename="releve.txt")
m.add_attachment(b"\x89PNG\r\n\x1a\nfaux", maintype="image", subtype="png", filename="photo.png")

r = ia.analyser([("plainte.eml", m.as_bytes(), "message/rfc822")], appelant=faux_modele({
    "client": "ID LOGISTICS", "contact": "Marie Martin <m.martin@idlogistics.test>",
    "ref_produit": "351/0075", "numero_commande": "9929808", "date_nc": "2026-11-30",
    "quantite_concernee": None, "observation": "Doublons de numérotation.", "type_nc": "client",
    "gravite": "majeure", "a_verifier": []}))
check("eml : objet lu", "Réclamation commande 9929808" in VU["texte"])
check("eml : corps HTML lu sans balises", "351/0075" in VU["texte"] and "<b>" not in VU["texte"])
check("eml : pièce jointe texte lue", "4 rouleaux" in VU["texte"])
check("eml : photo jointe envoyée en image", sum(1 for b in VU["blocs"] if b.get("type") == "image"), 1)
check("champs rendus", (r["champs"]["client"], r["champs"]["gravite"]), ("ID LOGISTICS", "majeure"))
check("quantité absente reste vide", r["champs"]["quantite_concernee"], None)

r = ia.analyser([], texte_colle="Bonjour, étiquettes décollées", clients_connus=["ID LOGISTICS"],
                appelant=faux_modele({"observation": "Étiquettes décollées.", "type_nc": "autre",
                                      "gravite": "énorme", "date_nc": "30/11/2026", "a_verifier": "x"}))
check("texte collé lu", "étiquettes décollées" in VU["texte"])
check("clients connus transmis", "ID LOGISTICS" in VU["texte"])
check("origine hors liste → client", r["champs"]["type_nc"], "client")
check("gravité hors liste → mineure", r["champs"]["gravite"], "mineure")
check("date mal formée écartée", r["champs"]["date_nc"], None)
check("a_verifier non liste → vide", r["champs"]["a_verifier"], [])

try:
    ia.analyser([("x.bin", b"\x00\x01", "application/octet-stream")], appelant=faux_modele({}))
    check("rien de lisible refusé", False)
except ia.LecturePlainteErreur as e:
    check("rien de lisible refusé", "Rien de lisible" in str(e))

from tests.test_outlook_msg import _fabriquer_cfb
vrai_msg = _fabriquer_cfb({
    "__substg1.0_0037001F": "Etiquettes illisibles sur palette 3".encode("utf-16le"),
    "__substg1.0_1000001F": "Palette 3 refusée au quai.".encode("utf-16le"),
})
ia.analyser([("mail.msg", vrai_msg, "application/vnd.ms-outlook")],
            appelant=faux_modele({"observation": "x", "type_nc": "client", "gravite": "mineure", "a_verifier": []}))
check("msg : objet et corps lus", "Etiquettes illisibles sur palette 3" in VU["texte"]
      and "Palette 3 refusée au quai." in VU["texte"])

# Endpoint
USER = {"id": 1, "email": "q@exemple.test", "nom": "Q", "role": "direction"}
rq.get_current_user = lambda request: USER
app = FastAPI()
app.include_router(rq.router)
c = TestClient(app)
c.post("/api/qualite/nc", json={"client_fournisseur": "ID LOGISTICS", "description": "x"})
avant = None
with get_db() as conn:
    avant = conn.execute("SELECT COUNT(*) FROM nc_dossiers").fetchone()[0]
recu = {}
orig = ia.analyser
ia.analyser = lambda lus, texte_colle="", clients_connus=None: recu.update(lus=lus, texte=texte_colle, clients=clients_connus) or {
    "champs": {"client": "ID LOGISTICS"}, "notes": [], "modele": "test"}
rep = c.post("/api/qualite/nc-analyse-plainte", data={"texte": "plainte"},
             files=[("fichiers", ("a.pdf", b"%PDF", "application/pdf")), ("fichiers", ("b.png", b"png", "image/png"))])
ia.analyser = orig
check("endpoint : 200", rep.status_code, 200)
check("endpoint : fichiers transmis", [x[0] for x in recu["lus"]], ["a.pdf", "b.png"])
check("endpoint : clients connus", recu["clients"], ["ID LOGISTICS"])
with get_db() as conn:
    check("endpoint : rien écrit en base", conn.execute("SELECT COUNT(*) FROM nc_dossiers").fetchone()[0], avant)
rep = c.post("/api/qualite/nc-analyse-plainte", data={"texte": ""})
check("endpoint : dépôt vide → 422", rep.status_code, 422)

print()
if ECHECS:
    print(f"{len(ECHECS)} échec(s)")
    sys.exit(1)
print("Tous les contrôles passent.")
