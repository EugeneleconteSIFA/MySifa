"""
Note produit rédigée depuis un document (savoir_note_ia).

Lancer : python3 tests/test_savoir_note_ia.py
Le modèle est remplacé par `appelant` : on vérifie la lecture du document, ce
qui est envoyé, le nettoyage de la réponse et les photos à joindre.
"""
import os
import sys
from email.message import EmailMessage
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


from app.services import savoir_note_ia as sn

# Email de réclamation : corps HTML avec un logo intégré (cid), une photo jointe.
msg = EmailMessage()
msg["From"] = "Acheteur <acheteur@client.example>"
msg["To"] = "commercial@fournisseur.example"
msg["Subject"] = "Problème d'enroulement étiquette FZ00"
msg.set_content("Une dizaine de colis ont un problème d'enroulement, rouleaux inutilisables.")
msg.add_alternative('<p>Une dizaine de colis ont un problème d\'enroulement.</p><img src="cid:logo1">',
                    subtype="html")
msg.get_payload()[1].add_related(b"\x89PNG\r\n\x1a\nlogo", maintype="image", subtype="png", cid="<logo1>")
msg.add_attachment(b"\xff\xd8\xff\xe0photo-defaut", maintype="image", subtype="jpeg", filename="Media.jpg")
eml = msg.as_bytes()

recu = {}


def faux_modele(blocs):
    recu["blocs"] = blocs
    return {"texte": "Réclamation du 14/12/2026 : une dizaine de colis mal enroulés. "
                     "Rouleaux inutilisables chez le client. Vérifier le sens d'enroulement. "
                     "Quatrième phrase de trop.",
            "type": "reclamation", "alerte_planning": True, "a_verifier": ["Lot non cité", ""]}


res = sn.proposer("1013/0068", "reclamation.eml", eml, "message/rfc822", appelant=faux_modele)
texte_envoye = recu["blocs"][-1]["text"]
check("la référence produit est donnée au modèle", "1013/0068" in texte_envoye, True)
check("l'objet de l'email est lu", "Problème d'enroulement" in texte_envoye, True)
check("trois phrases au plus", res["texte"].count("."), 3)
check("la phrase de trop est coupée", "Quatrième" in res["texte"], False)
check("type repris", res["type"], "reclamation")
check("libellé du type", res["type_label"], "Reclamation client")
check("signalée au planning", res["alerte_planning"], True)
check("points à vérifier nettoyés", res["a_verifier"], ["Lot non cité"])
check("photo jointe retrouvée, logo intégré écarté", [p[0] for p in res["photos"]], ["Media.jpg"])

res2 = sn.proposer("1013/0068", "note.txt", "Rien à signaler.".encode(), "text/plain",
                   appelant=lambda b: {"texte": "Ok.", "type": "inconnu", "alerte_planning": 0,
                                       "a_verifier": None})
check("type inconnu ramené à autre", res2["type"], "autre")
check("pas de photo hors email", res2["photos"], [])

check("un nombre décimal ne coupe pas la phrase",
      sn._limiter("Tension à 3.5 bars. Vérifier le mandrin de 76.2 mm. Contrôler. Trop."),
      "Tension à 3.5 bars. Vérifier le mandrin de 76.2 mm. Contrôler.")

for doc, attendu in ((b"", "Fichier vide."),):
    try:
        sn.proposer("1013/0068", "x.txt", doc, appelant=faux_modele)
        check("fichier vide refusé", False, True)
    except sn.NoteDocumentErreur as e:
        check("fichier vide refusé", str(e), attendu)
try:
    sn.proposer("1013/0068", "x.txt", b"contenu", appelant=lambda b: {"texte": "  "})
    check("note vide refusée", False, True)
except sn.NoteDocumentErreur:
    check("note vide refusée", True, True)

print()
if FAIL:
    print(f"{len(FAIL)} echec(s) : " + ", ".join(FAIL))
    sys.exit(1)
print("Tous les controles passent.")
