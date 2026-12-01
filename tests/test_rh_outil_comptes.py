"""
MyRH : import des employés actuels, compte désactivé, archives
(app/routers/rh_outil_comptes.py).

Lancer : python3 tests/test_rh_outil_comptes.py

Ce test verrouille :
1. L'import ne prend que les comptes actifs non suivis ; date d'arrivée =
   début de contrat de la fiche Paie ; éléments exigés attribués.
2. Désactiver un compte le passe à actif = 0 et ferme ses sessions ; on ne
   désactive ni son propre compte ni sans le droit de gérer les comptes.
3. Archiver sort l'employé de la liste active (et du widget), avec date et
   motif ; restaurer le remet, compte réactivé sur demande.
4. Mot de passe : remplacé (haché), sessions fermées, 8 caractères minimum,
   droit de gérer les comptes exigé.
5. Fusion : le dossier de l'absorbé rejoint le gardé (élément commun gardé
   une fois, coché si l'un l'était, pièces réunies), date d'arrivée la plus
   ancienne, contrat repris s'il manque, compte absorbé désactivé sur demande.
"""

import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="mysifa_rh_comptes_test_")
os.environ["DB_PATH"] = os.path.join(_tmp, "test.db")
os.environ["ERP_MIRROR_DB"] = os.path.join(_tmp, "erp_mirror.db")

RACINE = Path(__file__).resolve().parents[1]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

import database  # noqa: E402,F401  (shim d'abord, voir CLAUDE.md)
from database import get_db  # noqa: E402
from fastapi import HTTPException  # noqa: E402
from app.routers import rh_outil, rh_outil_comptes as rc  # noqa: E402

_now = datetime.now().isoformat(timespec="seconds")
with get_db() as _c:
    def _compte(email, nom, role, actif=1):
        return _c.execute("INSERT INTO users (email,nom,password_hash,role,actif,created_at) VALUES (?,?,?,?,?,?)",
                          (email, nom, "x", role, actif, _now)).lastrowid
    U_AUTEUR = _compte("auteur.test@local", "Auteur Test", "administration")
    U_ANNE = _compte("anne.test@local", "Anne Test", "fabrication")
    U_BOB = _compte("bob.test@local", "Bob Test", "logistique")
    U_OLD = _compte("old.test@local", "Ancien Test", "logistique", actif=0)
    _c.execute("INSERT INTO paie_employes (user_id, contrat_type, date_debut, updated_at, updated_by) "
               "VALUES (?,?,?,?,?)", (U_BOB, "CDI", "2019-03-04", _now, "compta@local"))
    DOC = _c.execute("INSERT INTO rh_outil_documents (libelle, cree_le, obligatoire) VALUES ('RIB test', ?, 1)", (_now,)).lastrowid
    _c.execute("INSERT INTO sessions (user_id, token, created_at, expires_at) VALUES (?,?,?,?)",
               (U_ANNE, "jeton-test", _now, "2099-01-01T00:00:00"))
    _c.commit()

AUTEUR = {"id": U_AUTEUR, "nom": "Auteur Test", "email": "auteur.test@local", "role": "administration"}
DROIT = {"gerer": True}
rh_outil._require = lambda request: AUTEUR
rc._require = lambda request: AUTEUR
rc.can_access_settings_contacts = lambda u: DROIT["gerer"]
rh_outil.log_action = lambda **k: None
rc.log_action = lambda **k: None

ECHECS = []


def check(label, obtenu, attendu=True):
    ok = obtenu == attendu
    print(("ok   " if ok else "KO   ") + label.ljust(62) + ("" if ok else f"{obtenu!r}   attendu {attendu!r}"))
    if not ok:
        ECHECS.append(label)


def statut(f):
    try:
        f()
    except HTTPException as e:
        return e.status_code
    return 200


def membre(uid):
    with get_db() as c:
        return c.execute("SELECT * FROM rh_outil_membres WHERE user_id=?", (uid,)).fetchone()


def actif(uid):
    with get_db() as c:
        return c.execute("SELECT actif FROM users WHERE id=?", (uid,)).fetchone()[0]


# 1. Import.
r = rc.importer_comptes(rc.ImportIn(user_ids=[U_ANNE, U_BOB, U_OLD]), None)
check("import : deux comptes actifs ajoutés", r["ajoutes"], 2)
check("import : compte désactivé ignoré", r["ignores"], 1)
check("import : date d'arrivée = début du contrat", membre(U_BOB)["date_arrivee"], "2019-03-04")
check("import : sans fiche Paie, arrivée vide", membre(U_ANNE)["date_arrivee"], None)
with get_db() as c:
    n_doc = c.execute("SELECT COUNT(*) FROM rh_outil_membre_documents WHERE document_id=?", (DOC,)).fetchone()[0]
check("import : document obligatoire attribué", n_doc, 2)
r = rc.importer_comptes(rc.ImportIn(user_ids=[U_ANNE]), None)
check("import rejoué : rien en double", r["ajoutes"], 0)
M_ANNE, M_BOB = membre(U_ANNE)["id"], membre(U_BOB)["id"]

# 2. Compte.
DROIT["gerer"] = False
check("désactiver sans le droit : 403", statut(lambda: rc.set_compte(M_ANNE, rc.CompteIn(actif=False), None)), 403)
DROIT["gerer"] = True
rc.set_compte(M_ANNE, rc.CompteIn(actif=False), None)
check("compte désactivé", actif(U_ANNE), 0)
with get_db() as c:
    n_s = c.execute("SELECT COUNT(*) FROM sessions WHERE user_id=?", (U_ANNE,)).fetchone()[0]
check("sessions fermées", n_s, 0)
rc.set_compte(M_ANNE, rc.CompteIn(actif=True), None)
check("compte réactivé", actif(U_ANNE), 1)
rc.importer_comptes(rc.ImportIn(user_ids=[U_AUTEUR]), None)
M_AUTEUR = membre(U_AUTEUR)["id"]
check("son propre compte : refusé", statut(lambda: rc.set_compte(M_AUTEUR, rc.CompteIn(actif=False), None)), 400)

# 3. Archives.
check("motif inconnu refusé", statut(lambda: rc.set_archive(M_BOB, rc.ArchiveIn(archive=True, motif="Vacances"), None)), 400)
rc.set_archive(M_BOB, rc.ArchiveIn(archive=True, date_sortie="2026-11-30", motif="Retraite", compte=True), None)
actifs = {m["id"] for m in rh_outil.list_membres(None)["membres"]}
archives = {m["id"]: m for m in rh_outil.list_membres(None, archives=True)["membres"]}
check("archivé : hors de la liste active", M_BOB in actifs, False)
check("archivé : dans les archives", M_BOB in archives)
check("archivé : date et motif", (archives[M_BOB]["date_sortie"], archives[M_BOB]["motif_sortie"]), ("2026-11-30", "Retraite"))
check("archivé : compte désactivé", actif(U_BOB), 0)
check("archivé : dossier conservé", DOC in {d["element_id"] for d in archives[M_BOB]["documents"]})
check("déjà archivé : 409", statut(lambda: rc.set_archive(M_BOB, rc.ArchiveIn(archive=True, motif="Retraite"), None)), 409)
rc.set_archive(M_BOB, rc.ArchiveIn(archive=False, compte=True), None)
check("restauré : de retour dans la liste", M_BOB in {m["id"] for m in rh_outil.list_membres(None)["membres"]})
check("restauré : compte réactivé", actif(U_BOB), 1)
check("résumé : aucune archive", rc.resume_archives(None)["archives"], 0)

# 4. Mot de passe.
from services.auth_service import verify_password  # noqa: E402
with get_db() as c:
    c.execute("INSERT INTO sessions (user_id, token, created_at, expires_at) VALUES (?,?,?,?)",
              (U_ANNE, "jeton-test-2", _now, "2099-01-01T00:00:00"))
    c.commit()
check("mot de passe trop court : 400", statut(lambda: rc.set_mot_de_passe(M_ANNE, rc.MotDePasseIn(password="court"), None)), 400)
DROIT["gerer"] = False
check("mot de passe sans le droit : 403", statut(lambda: rc.set_mot_de_passe(M_ANNE, rc.MotDePasseIn(password="nouveau-mdp-1"), None)), 403)
DROIT["gerer"] = True
rc.set_mot_de_passe(M_ANNE, rc.MotDePasseIn(password="nouveau-mdp-1"), None)
with get_db() as c:
    h_ = c.execute("SELECT password_hash FROM users WHERE id=?", (U_ANNE,)).fetchone()[0]
    n_s = c.execute("SELECT COUNT(*) FROM sessions WHERE user_id=?", (U_ANNE,)).fetchone()[0]
check("mot de passe : nouveau hash valide", verify_password("nouveau-mdp-1", h_))
check("mot de passe : sessions fermées", n_s, 0)

# 5. Fusion : Anne (gardée) absorbe « Anne bis », doublon avec un autre compte.
with get_db() as c:
    U_BIS = c.execute("INSERT INTO users (email,nom,password_hash,role,actif,created_at) VALUES (?,?,?,?,1,?)",
                      ("anne.bis@local", "Anne Test bis", "x", "fabrication", _now)).lastrowid
    c.execute("INSERT INTO paie_employes (user_id, contrat_type, date_debut, updated_at, updated_by) VALUES (?,?,?,?,?)",
              (U_BIS, "CDI", "2020-01-06", _now, "compta@local"))
    F = c.execute("INSERT INTO rh_outil_formations (libelle, cree_le) VALUES ('Formation test fusion', ?)", (_now,)).lastrowid
    c.commit()
rc.importer_comptes(rc.ImportIn(user_ids=[U_BIS]), None)
M_BIS = membre(U_BIS)["id"]
with get_db() as c:
    c.execute("UPDATE rh_outil_membre_documents SET fait=1 WHERE membre_id=? AND document_id=?", (M_BIS, DOC))
    a_bis = c.execute("SELECT id FROM rh_outil_membre_documents WHERE membre_id=? AND document_id=?", (M_BIS, DOC)).fetchone()[0]
    c.execute("INSERT INTO rh_outil_pieces (attribution_id, nom, fichier, mime, taille, ajoute_le, cible) "
              "VALUES (?, 'rib.pdf', 'x/rib.pdf', 'application/pdf', 10, ?, 'document')", (a_bis, _now))
    c.execute("INSERT INTO rh_outil_membre_formations (membre_id, formation_id, fait, ajoute_le) VALUES (?,?,1,?)", (M_BIS, F, _now))
    c.commit()
check("fusion avec soi-même : 400", statut(lambda: rc.fusionner(rc.FusionIn(garder=M_ANNE, absorber=M_ANNE), None)), 400)
r = rc.fusionner(rc.FusionIn(garder=M_ANNE, absorber=M_BIS, desactiver=True), None)
with get_db() as c:
    d = c.execute("SELECT id, fait FROM rh_outil_membre_documents WHERE membre_id=? AND document_id=?", (M_ANNE, DOC)).fetchall()
    n_p = c.execute("SELECT COUNT(*) FROM rh_outil_pieces WHERE attribution_id=? AND cible='document'", (d[0]["id"],)).fetchone()[0]
    f_ = c.execute("SELECT fait FROM rh_outil_membre_formations WHERE membre_id=? AND formation_id=?", (M_ANNE, F)).fetchone()
    pe = c.execute("SELECT contrat_type FROM paie_employes WHERE user_id=?", (U_ANNE,)).fetchone()
check("fusion : document commun gardé une fois", len(d), 1)
check("fusion : coché si l'un l'était", d[0]["fait"], 1)
check("fusion : pièce jointe réunie", n_p, 1)
check("fusion : formation propre à l'absorbé reprise", bool(f_ and f_["fait"]))
check("fusion : absorbé retiré du suivi", membre(U_BIS), None)
check("fusion : date d'arrivée reprise de l'absorbé", membre(U_ANNE)["date_arrivee"], "2020-01-06")
check("fusion : contrat repris (Anne n'en avait pas)", pe["contrat_type"] if pe else None, "CDI")
check("fusion : compte absorbé désactivé", actif(U_BIS), 0)
check("fusion : compte gardé intact", actif(U_ANNE), 1)

if ECHECS:
    print(f"\n{len(ECHECS)} échec(s)")
    sys.exit(1)
print("\nTout est vert.")
