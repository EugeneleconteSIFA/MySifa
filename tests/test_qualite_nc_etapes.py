"""
Non-conformités : étapes majeures, pièces jointes par étape, NC non vues
(app/routers/qualite.py, migration qualite_nc_etapes_majeures).

Ce que ce test verrouille :

- une étape peut être marquée majeure, à la création comme à la modification ;
- un fichier envoyé avec `suivi_id` est rattaché à l'étape et revient dans
  `suivis[].fichiers` ; supprimer l'étape le rend à la NC, sans le perdre ;
- un `suivi_id` d'une autre NC est refusé ;
- l'email au client part avec les pièces choisies et laisse une trace sur
  l'étape ; une adresse invalide est refusée avant tout envoi ;
- l'information interne part aux seuls rôles de NC_ETAPE_MAJEURE_ROLES ;
- une NC modifiée par un autre compte dans `nc_unread` jusqu'à ce qu'on l'ouvre ;
  ses propres modifications ne comptent pas.

Lancer : python3 tests/test_qualite_nc_etapes.py
"""

import os
import sys
import tempfile
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

_TMP = tempfile.mkdtemp(prefix="mysifa_nc_etapes_")
os.environ["DB_PATH"] = os.path.join(_TMP, "test.db")

import database  # noqa: E402,F401  — toujours avant tout app.* (cf. CLAUDE.md)

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.routers.qualite as rq  # noqa: E402
import app.services.email_service as es  # noqa: E402
from database import get_db  # noqa: E402

ECHECS = []


def check(label, obtenu, attendu=True):
    ok = obtenu == attendu
    print(("ok   " if ok else "KO   ") + label.ljust(64)
          + ("" if ok else f"{obtenu!r}   attendu {attendu!r}"))
    if not ok:
        ECHECS.append(label)


with get_db() as conn:
    for uid, nom, email, role in (
        (9001, "Jeanne Qualité", "jeanne@exemple.test", "administration"),
        (9002, "Paul Direction", "paul@exemple.test", "direction"),
        (9003, "Léa Fabrication", "lea@exemple.test", "fabrication"),
    ):
        conn.execute(
            "INSERT INTO users (id, nom, email, password_hash, role, actif, created_at) VALUES (?,?,?,?,?,1,?)",
            (uid, nom, email, "x", role, "2026-12-01T08:00:00"),
        )
    conn.commit()

COURANT = {"u": {"id": 9001, "email": "jeanne@exemple.test", "nom": "Jeanne Qualité", "role": "administration"}}
PAUL = {"id": 9002, "email": "paul@exemple.test", "nom": "Paul Direction", "role": "direction"}
rq.get_current_user = lambda request: COURANT["u"]
rq.QUALITE_UPLOAD_DIR = os.path.join(_TMP, "qualite")
os.makedirs(rq.QUALITE_UPLOAD_DIR, exist_ok=True)

ENVOIS = []
es.send_email = lambda to, subject, html, **kw: ENVOIS.append({"to": to, "subject": subject, "html": html, **kw}) or True

app = FastAPI()
app.include_router(rq.router)
c = TestClient(app)

nc = c.post("/api/qualite/nc", json={"client_fournisseur": "ID LOGISTICS", "description": "Doublon",
                                     "type_nc": "client", "ref_client": "351/0075", "numero_ar": "9929808"}).json()
nid = nc["id"]

r = c.post(f"/api/qualite/nc/{nid}/suivis", json={"texte": "Avoir émis.", "majeure": True}).json()
sid = r["suivi_cree_id"]
et = next(s for s in r["suivis"] if s["id"] == sid)
check("étape créée majeure", et["majeure"])

up = c.post(f"/api/qualite/nc/{nid}/fichiers", files={"file": ("avoir.pdf", b"%PDF-1.4 test", "application/pdf")},
            data={"suivi_id": str(sid)})
check("upload rattaché à l'étape", up.status_code, 200)
r = c.get(f"/api/qualite/nc/{nid}").json()
et = next(s for s in r["suivis"] if s["id"] == sid)
check("fichier listé sur l'étape", [f["original_name"] for f in et["fichiers"]], ["avoir.pdf"])
fid = et["fichiers"][0]["id"]

autre = c.post("/api/qualite/nc", json={"client_fournisseur": "AUTRE", "description": "x"}).json()
r = c.post(f"/api/qualite/nc/{autre['id']}/fichiers", files={"file": ("a.txt", b"a", "text/plain")},
           data={"suivi_id": str(sid)})
check("suivi_id d'une autre NC refusé", r.status_code, 404)

d = c.get(f"/api/qualite/nc/{nid}/suivis/{sid}/email-client").json()
check("brouillon : objet cite la référence", "351/0075" in d["objet"])
check("brouillon : message reprend l'étape", "Avoir émis." in d["message"])

r = c.post(f"/api/qualite/nc/{nid}/suivis/{sid}/email-client",
           json={"destinataires": ["pas-une-adresse"], "objet": "o", "message": "m"})
check("adresse invalide refusée", r.status_code, 400)
check("rien envoyé sur adresse invalide", len(ENVOIS), 0)

r = c.post(f"/api/qualite/nc/{nid}/suivis/{sid}/email-client",
           json={"destinataires": ["qualite@client.test"], "objet": "NC 351/0075", "message": "Bonjour\n\nAvoir émis.",
                 "fichiers": [fid]})
check("email client envoyé", r.status_code, 200)
check("pièce jointe transmise", [a["filename"] for a in (ENVOIS[-1].get("attachments") or [])], ["avoir.pdf"])
check("réponse au rédacteur", ENVOIS[-1].get("reply_to"), "jeanne@exemple.test")
check("email client : envoyé depuis la boîte du rédacteur", ENVOIS[-1].get("from_upn"), "jeanne@exemple.test")
et = next(s for s in r.json()["suivis"] if s["id"] == sid)
check("trace de l'envoi sur l'étape", et["email_client_dest"], "qualite@client.test")
d = c.get(f"/api/qualite/nc/{nid}/suivis/{sid}/email-client").json()
check("adresse reproposée ensuite", d["contacts"], ["qualite@client.test"])

r = c.post(f"/api/qualite/nc/{nid}/suivis/{sid}/prevenir")
check("information interne envoyée", r.status_code, 200)
dest = ENVOIS[-1]["to"]
check("direction et administration prévenues", {"jeanne@exemple.test", "paul@exemple.test"} <= set(dest))
check("fabrication non prévenue", "lea@exemple.test" in dest, False)
check("lien vers la NC", f"/qualite?nc={nid}" in ENVOIS[-1]["html"])
check("info interne : envoyée depuis la boîte de qui prévient", ENVOIS[-1].get("from_upn"), "jeanne@exemple.test")

# Liste des personnes prévenues : choix à l'envoi, puis liste par défaut enregistrée
d = c.get("/api/qualite/nc-destinataires-internes").json()
check("liste par défaut = rôles tant qu'elle n'est pas réglée", d["personnalisee"], False)
check("fabrication proposée en ajout", 9003 in [x["id"] for x in d["candidats"]])
check("pas d'adresse exposée", "email" in str(d), False)
c.post(f"/api/qualite/nc/{nid}/suivis/{sid}/prevenir", json={"user_ids": [9003]})
check("choix à l'envoi respecté", ENVOIS[-1]["to"], ["lea@exemple.test"])
r = c.post(f"/api/qualite/nc/{nid}/suivis/{sid}/prevenir", json={"user_ids": []})
check("choix vide refusé", r.status_code, 400)
check("liste par défaut vide refusée", c.put("/api/qualite/nc-destinataires-internes", json={"user_ids": []}).status_code, 400)
d = c.put("/api/qualite/nc-destinataires-internes", json={"user_ids": [9002, 9003]}).json()
check("liste par défaut enregistrée", (d["personnalisee"], sorted(x["id"] for x in d["liste"])), (True, [9002, 9003]))
c.post(f"/api/qualite/nc/{nid}/suivis/{sid}/prevenir")
check("envoi sans choix = liste enregistrée", sorted(ENVOIS[-1]["to"]), ["lea@exemple.test", "paul@exemple.test"])

# NC non vues : Paul ne l'a jamais ouverte, Jeanne l'a modifiée
time.sleep(1.1)  # horodatage à la seconde : la modification doit suivre la dernière visite
COURANT["u"] = PAUL
b = c.get("/api/qualite/badges").json()
check("Paul : 2 NC modifiées non vues", b["nc_unread"], 2)
lst = {n["id"]: n["non_vue"] for n in c.get("/api/qualite/nc").json()}
check("liste : NC marquée non vue", lst[nid])
c.get(f"/api/qualite/nc/{nid}")
check("ouverte : plus comptée", c.get("/api/qualite/badges").json()["nc_unread"], 1)
time.sleep(1.1)
c.put(f"/api/qualite/nc/{nid}/suivis/{sid}", json={"texte": "Avoir émis (corrigé).", "majeure": False})
check("sa propre modification ne compte pas", c.get("/api/qualite/badges").json()["nc_unread"], 1)
COURANT["u"] = {"id": 9001, "email": "jeanne@exemple.test", "nom": "Jeanne Qualité", "role": "administration"}
check("Jeanne : la modif de Paul compte", c.get("/api/qualite/badges").json()["nc_unread"], 1)

r = c.get(f"/api/qualite/nc/{nid}").json()
et = next(s for s in r["suivis"] if s["id"] == sid)
check("étape démarquée majeure", et["majeure"], False)
c.delete(f"/api/qualite/nc/{nid}/suivis/{sid}")
fichiers = c.get(f"/api/qualite/nc/{nid}/fichiers").json()
check("étape supprimée : fichier rendu à la NC", [(f["original_name"], f["suivi_id"]) for f in fichiers], [("avoir.pdf", None)])

print()
if ECHECS:
    print(f"{len(ECHECS)} échec(s)")
    sys.exit(1)
print("Tous les contrôles passent.")
