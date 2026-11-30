"""
Explorateur GED — actions sur une sélection (app/routers/qualite_ged_lot.py).

Ce que ce test verrouille :

- la mise à la corbeille d'une sélection (fichiers + dossier) se fait sous UN
  trash_id : une seule ligne dans la corbeille, et une seule restauration
  remet tout en place, sous-dossiers et contenu compris ;
- un document en corbeille sort de la recherche plein texte, et y revient
  après restauration ;
- une sélection vide ou trop grande est refusée ;
- le ZIP d'une sélection contient l'arborescence des dossiers choisis et les
  fichiers choisis à la racine, sans écraser deux fichiers de même nom.

Lancer : python3 tests/test_qualite_ged_lot.py
"""

import io
import os
import sys
import tempfile
import zipfile
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

_TMP = tempfile.mkdtemp(prefix="mysifa_ged_lot_")
os.environ["DB_PATH"] = os.path.join(_TMP, "test.db")

import database  # noqa: E402,F401  — toujours avant tout app.* (cf. CLAUDE.md)

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.routers.qualite_ged as r_ged  # noqa: E402
import app.routers.qualite_ged_lot as r_lot  # noqa: E402

ECHECS = []


def check(label, obtenu, attendu=True):
    ok = obtenu == attendu
    print(("ok   " if ok else "KO   ") + label.ljust(64)
          + ("" if ok else f"{obtenu!r}   attendu {attendu!r}"))
    if not ok:
        ECHECS.append(label)


USER = {"id": 1, "email": "qualite@exemple.test", "nom": "Jeanne Qualité", "role": "direction"}

# Fichiers écrits dans le dossier temporaire, jamais dans data/uploads
r_ged.GED_DIR = os.path.join(_TMP, "ged")
r_ged._require_ged = lambda request: USER
r_lot._require_ged = lambda request: USER

app = FastAPI()
app.include_router(r_ged.router)
app.include_router(r_lot.router)
client = TestClient(app)


def dossier(nom, parent=None):
    r = client.post("/api/qualite/ged/folders", json={"parent_id": parent, "nom": nom})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def envoyer(folder_id, nom, contenu):
    r = client.post(f"/api/qualite/ged/folders/{folder_id}/files",
                    files=[("files", (nom, contenu, "text/plain"))])
    assert r.status_code == 200, r.text
    return r.json()["created"][0]["id"]


def recherche(q):
    r = client.get("/api/qualite/ged/search", params={"q": q})
    return {x["id"] for x in r.json().get("results", [])}


# ─── Arborescence de départ ──────────────────────────────────────────
A = dossier("Audits")
A1 = dossier("2026", A)
B = dossier("Clients")
fa1 = envoyer(A1, "rapport.txt", b"rapport audit zebulon")
fb = envoyer(B, "rapport.txt", b"homonyme dans Clients")
fr = envoyer(0, "racine.txt", b"document racine zebulon")

check("le document est trouvable avant corbeille", fa1 in recherche("zebulon"))

# ─── Corbeille groupée ───────────────────────────────────────────────
r = client.post("/api/qualite/ged/lot/corbeille", json={"fichiers": [fr], "dossiers": [A]})
check("corbeille groupée acceptée", r.status_code, 200)
tid = r.json()["trash_id"]
check("dossier, sous-dossier et fichier comptés", r.json()["count"], 3)

groupes = client.get("/api/qualite/ged/trash").json()["groups"]
check("une seule ligne dans la corbeille", len(groupes), 1)
check("la ligne porte le trash_id du geste", groupes[0]["trash_id"], tid)
check("contenu du sous-dossier parti avec lui",
      fa1 in {f["id"] for f in groupes[0]["files"]})
check("document en corbeille absent de la recherche", fa1 in recherche("zebulon"), False)

racine = client.get("/api/qualite/ged/folders/0").json()
check("dossier retiré de la racine", A in {f["id"] for f in racine["folders"]}, False)
check("fichier retiré de la racine", fr in {f["id"] for f in racine["files"]}, False)

r = client.post(f"/api/qualite/ged/trash/{tid}/restore")
check("restauration en un geste", r.status_code, 200)
racine = client.get("/api/qualite/ged/folders/0").json()
check("dossier restauré", A in {f["id"] for f in racine["folders"]})
check("fichier restauré", fr in {f["id"] for f in racine["files"]})
check("sous-dossier restauré",
      A1 in {f["id"] for f in client.get(f"/api/qualite/ged/folders/{A}").json()["folders"]})
check("document restauré de nouveau trouvable", fa1 in recherche("zebulon"))

# ─── Refus ───────────────────────────────────────────────────────────
check("sélection vide refusée",
      client.post("/api/qualite/ged/lot/corbeille", json={}).status_code, 400)
check("sélection trop grande refusée",
      client.post("/api/qualite/ged/lot/corbeille",
                  json={"fichiers": list(range(1, r_lot.LOT_MAX + 2))}).status_code, 400)
check("éléments inexistants : 404",
      client.post("/api/qualite/ged/lot/corbeille", json={"fichiers": [999999]}).status_code, 404)
check("ZIP vide refusé", client.get("/api/qualite/ged/lot/zip").status_code, 400)

# ─── ZIP d'une sélection ─────────────────────────────────────────────
r = client.get("/api/qualite/ged/lot/zip", params={"dossiers": str(A), "fichiers": f"{fb},{fr}"})
check("ZIP servi", r.status_code, 200)
check("ZIP en pièce jointe", "attachment" in r.headers.get("content-disposition", ""))
noms = set(zipfile.ZipFile(io.BytesIO(r.content)).namelist())
check("arborescence du dossier conservée", "Audits/2026/rapport.txt" in noms)
check("fichier choisi à la racine", "racine.txt" in noms)
check("homonyme à la racine gardé", "rapport.txt" in noms)

r = client.get("/api/qualite/ged/lot/zip", params={"fichiers": f"{fa1},{fb}"})
noms = set(zipfile.ZipFile(io.BytesIO(r.content)).namelist())
check("deux fichiers de même nom : le second suffixé",
      noms, {"rapport.txt", "rapport (2).txt"})

r = client.get("/api/qualite/ged/lot/zip", params={"dossiers": str(A)})
check("ZIP d'un seul dossier nommé d'après lui",
      "filename=Audits.zip" in r.headers.get("content-disposition", ""))

print()
if ECHECS:
    print(f"{len(ECHECS)} échec(s) : {', '.join(ECHECS)}")
    sys.exit(1)
print("Tous les contrôles passent.")
