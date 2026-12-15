"""Comptes homonymes : on les distingue dans les destinataires des étapes
majeures de NC, et l'Outil RH ne crée pas un second compte à une personne qui
en a déjà un.

Lancer : python3 tests/test_homonymes_comptes.py
"""
import sqlite3
import sys

sys.path.insert(0, ".")
import database  # noqa: F401  (d'abord, toujours)
from app.routers.qualite import _precisions_homonymes
from app.routers.rh_outil import _compte_actif_meme_nom


def test_precisions():
    comptes = [
        {"id": 1, "nom": "Geraldine Themond", "email": "compta@entreprise.fr", "identifiant": "comptabilite.x"},
        {"id": 2, "nom": "GERALDINE THEMOND", "email": "perso@gmail.com", "identifiant": "geraldine.themond2"},
        {"id": 3, "nom": "Pascal Segard", "email": "p@entreprise.fr", "identifiant": "pascal.segard"},
        {"id": 4, "nom": "Élise Martin", "email": "a@entreprise.fr", "identifiant": "elise.martin"},
        {"id": 5, "nom": "elise martin", "email": "b@entreprise.fr", "identifiant": "elise.martin2"},
    ]
    p = _precisions_homonymes(comptes)
    assert p[1] == "entreprise.fr" and p[2] == "gmail.com", p
    assert 3 not in p, "un nom unique n'a pas de précision"
    assert p[4] == "elise.martin" and p[5] == "elise.martin2", "même domaine : l'identifiant"


def test_compte_meme_nom():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, nom TEXT, actif INTEGER)")
    conn.executemany("INSERT INTO users (nom, actif) VALUES (?, ?)",
                     [("Geraldine Themond", 1), ("Ancien Salarié", 0)])
    assert _compte_actif_meme_nom(conn, "GÉRALDINE  THEMOND") == "Geraldine Themond"
    assert _compte_actif_meme_nom(conn, "Ancien Salarie") is None, "un compte inactif ne bloque pas"
    assert _compte_actif_meme_nom(conn, "Nouvelle Personne") is None


if __name__ == "__main__":
    test_precisions()
    test_compte_meme_nom()
    print("OK")
