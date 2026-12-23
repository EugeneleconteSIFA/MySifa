"""
Données machine des tableaux de bord MyProd (app/services/machine_periode.py).

- une période additionne les jours du journal ; mètres, calage compris ;
- marche + arrêts + calage = temps de poste ;
- filtres machine, conducteur et dossier ; machine sans donnée absente ;
- bilan d'un dossier sur ses passages ;
- routes ouvertes à la vue globale de la production, pas à un opérateur ;
- rien n'est écrit dans la saisie.

Lancer : python3 tests/test_machine_periode.py
"""
import test_machine_journal as base  # noqa: F401  — base jetable et scénario

from database import get_db
from app.services import machine_periode as mp

FIN = base._ms(1600)


def _periode(machine, **k):
    with get_db() as conn:
        return mp.periode(conn, k.pop("du", base.JOUR), k.pop("au", base.JOUR), [machine],
                          maintenant_ms=FIN, **k)["machines"]


def test_periode():
    avant = base._nb_saisies()
    _, machine = base._scenario()
    (m,) = _periode(machine)
    t = m["totaux"]
    assert t["metres"] == 1866, t   # 1816 m de production + 50 m de calage
    assert (t["marche_s"], t["arret_s"], t["calage_s"], t["arrets_nb"]) == (1090, 210, 300, 2), t
    assert t["marche_s"] + t["arret_s"] + t["calage_s"] == t["ouverture_s"] == 1600, t
    assert t["vitesse"] == 100 and t["taux_marche"] == 0.681, t
    assert {c["code"]: c["duree_s"] for c in m["causes"]} == {"": 100, "53": 100}, m["causes"]
    assert list(m["par_jour"]) == [base.JOUR] and m["par_jour"][base.JOUR] == t
    assert m["par_operateur"] == {base.OPERATEUR: t}, m["par_operateur"]
    # Période plus large que les données : même total, début des données dit.
    (large,) = _periode(machine, du="2020-01-01", au=None)
    assert large["totaux"] == t and large["donnees_depuis"], large
    assert base._nb_saisies() == avant + 3, "rien n'est écrit dans la saisie"


def test_filtres():
    _, machine = base._scenario()
    (b,) = _periode(machine, dossiers=["B"])
    assert (b["totaux"]["metres"], b["totaux"]["calage_s"], b["totaux"]["arret_s"]) == (550, 300, 0), b
    assert _periode(machine, operateurs=[base.OPERATEUR])[0]["totaux"]["metres"] == 1866
    assert _periode(machine, operateurs=["907 - Quelqu'un d'autre"]) == []
    assert _periode("Machine sans automate") == []
    assert _periode(machine, du="2020-01-01", au="2020-01-31") == [], "avant les données"


def test_dossier():
    _, machine = base._scenario()
    with get_db() as conn:
        tous = mp.dossier(conn, "B", maintenant_ms=FIN)["machines"]
        m = next(x for x in tous if x["machine"] == machine)
        assert mp.dossier(conn, "inconnu", maintenant_ms=FIN)["machines"] == []
        assert mp.dossier(conn, "", maintenant_ms=FIN)["machines"] == []
    t = m["totaux"]
    assert (t["metres"], t["marche_s"], t["calage_s"], m["en_cours"]) == (550, 300, 300, True), m


def test_routes():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.routers import machine_direct as rt
    app = FastAPI()
    app.include_router(rt.router)
    cl = TestClient(app)
    d_origine = rt.get_current_user
    try:
        rt.get_current_user = lambda request: {"id": 1, "role": "direction", "nom": "D"}
        assert cl.get(f"/api/machine/periode?date_from={base.JOUR}&date_to={base.JOUR}").status_code == 200
        assert cl.get("/api/machine/dossier?no_dossier=B").status_code == 200
        assert cl.get("/api/machine/periode?date_from=hier").status_code == 400
        rt.get_current_user = lambda request: {"id": 2, "role": "fabrication", "nom": "F"}
        assert cl.get("/api/machine/periode").status_code == 403
        assert cl.get("/api/machine/dossier?no_dossier=B").status_code == 403
    finally:
        rt.get_current_user = d_origine


if __name__ == "__main__":
    for nom, fn in list(globals().items()):
        if nom.startswith("test_") and callable(fn):
            fn()
            print("ok ", nom)
    print("Tous les cas passent.")
