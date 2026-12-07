"""
Comptes : une même adresse email peut être partagée par plusieurs comptes
(boîte de service), tant que le prénom.nom diffère.

Lancer : python3 tests/test_users_email_partage.py

Ce test verrouille :
1. La migration users_email_partage retire l'unicité de l'email (base neuve).
2. Deux comptes au même email, noms différents : acceptés.
3. Même email ET même prénom.nom : refusé.
4. Connexion : par identifiant prénom.nom toujours ; par email seulement s'il
   n'est porté que par un compte. Email partagé + bon mot de passe : message
   qui demande l'identifiant ; mauvais mot de passe : message générique.
"""

import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="mysifa_email_partage_test_")
os.environ["DB_PATH"] = os.path.join(_tmp, "test.db")
os.environ["ERP_MIRROR_DB"] = os.path.join(_tmp, "erp_mirror.db")

RACINE = Path(__file__).resolve().parents[1]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

import database  # noqa: E402,F401  (shim d'abord, voir CLAUDE.md)
from database import get_db  # noqa: E402
from fastapi import HTTPException  # noqa: E402
from app.routers.auth import _doublon_email_nom  # noqa: E402
from app.services import auth_service  # noqa: E402

ECHECS = []


def check(label, obtenu, attendu=True):
    ok = obtenu == attendu
    print(f"{'ok  ' if ok else 'FAIL'} {label}")
    if not ok:
        ECHECS.append(f"{label} : obtenu {obtenu!r}, attendu {attendu!r}")


def login(cle, mdp):
    try:
        return auth_service.login_user(cle, mdp)["user"]["identifiant"]
    except HTTPException as e:
        return e.detail


_now = datetime.now().isoformat(timespec="seconds")
h = auth_service.hash_password
with get_db() as c:
    def compte(email, nom, ident, mdp):
        return c.execute(
            "INSERT INTO users (email,identifiant,nom,password_hash,role,actif,created_at) VALUES (?,?,?,?,?,1,?)",
            (email, ident, nom, h(mdp), "logistique", _now)).lastrowid
    compte("commandes@test.local", "Jean Dupont", "jean.dupont", "motdepasse-jean")
    try:
        compte("commandes@test.local", "Paul Martin", "paul.martin", "motdepasse-paul")
        check("deux comptes au même email acceptés", True)
    except Exception as e:
        check(f"deux comptes au même email acceptés ({e})", False)
    compte("seul@test.local", "Anne Seule", "anne.seule", "motdepasse-anne")
    c.commit()

    check("même email + même prénom.nom : doublon",
          _doublon_email_nom(c, "Commandes@test.local", "Jean Dupont"))
    check("même email, autre nom : pas doublon",
          _doublon_email_nom(c, "commandes@test.local", "Marie Curie"), False)
    check("même nom, autre email : pas doublon",
          _doublon_email_nom(c, "autre@test.local", "Jean Dupont"), False)

check("login identifiant (email partagé)", login("jean.dupont", "motdepasse-jean"), "jean.dupont")
check("login identifiant, autre compte", login("Paul.Martin", "motdepasse-paul"), "paul.martin")
check("login email non partagé", login("seul@test.local", "motdepasse-anne"), "anne.seule")
check("login email partagé + bon mdp : demande l'identifiant",
      "identifiant" in login("commandes@test.local", "motdepasse-jean"))
check("login email partagé + mauvais mdp : message générique",
      login("commandes@test.local", "faux-mdp-123"), "Identifiant/email ou mot de passe incorrect")

print()
if ECHECS:
    print("\n".join(ECHECS))
    sys.exit(1)
print("Tout est vert.")
