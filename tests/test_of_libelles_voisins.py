"""Libellés de la colonne voisine dans les OF lus en PDF (22/12/2026)."""
import sys, os, json, sqlite3
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import database  # noqa: F401  (d'abord, toujours)
from app.services.of_texte_colonnes import sans_libelle_voisin as net, reprendre

TEXTE = ("Bobinettes complètes Oui\nConditionnement Bobine de 550 étiquettes Cartons 21\n"
         "Tolerance 10% Autres cartons\nCartons Carton 385 x 385 x 208 mm Mandrins 366\n"
         "Mandrins dia. Tube 1500x25 Long. 103\n")


def test_valeurs_relevees():
    c = "conditionnement"
    assert net(c, "Bobine de 550 étiquettes Cartons 21") == "Bobine de 550 étiquettes"
    assert net(c, "Bobine de 340 étiquettes Cartons") == "Bobine de 340 étiquettes"
    assert net(c, "Bobine de 10.800 étiquettes (ou 582,98 m) Cartons 9") == "Bobine de 10.800 étiquettes (ou 582,98 m)"
    assert net(c, "Cartons 2") is None
    assert net(c, "Cartons de 500 étiquettes") == "Cartons de 500 étiquettes"
    assert net("tolerance", "0 % Autres cartons") == "0 %"
    assert net("tolerance", "Autres cartons") is None
    assert net("mandrins_dia", "Long. 108,2 Europe perdues") is None
    assert net("mandrins_dia", "Tube 1500x76") == "Tube 1500x76"
    assert net("machine", "DSI Cartons 2") == "DSI Cartons 2"


def test_lecture():
    from unittest.mock import patch
    from app.routers import of_import as m  # FastAPI requis (CI)
    with patch.object(m, "_extract_pdf_text", return_value=TEXTE):
        r = m.parse_of_pdf(b"")
    assert r["conditionnement"] == "Bobine de 550 étiquettes"
    assert r["tolerance"] == "10%"
    assert r["mandrins_dia"] == "Tube 1500x25"
    assert (r["nb_cartons"], r["mandrin_longueur"]) == (21, 103.0)
    vide = "Conditionnement Cartons 2\nTolerance Autres cartons\nMandrins dia. Long. Europe perdues\n"
    with patch.object(m, "_extract_pdf_text", return_value=vide):
        r = m.parse_of_pdf(b"")
    assert r["conditionnement"] is r["tolerance"] is r["mandrins_dia"] is None


def test_reprise():
    c = sqlite3.connect(":memory:"); c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE of_imports(id INTEGER PRIMARY KEY, conditionnement TEXT, tolerance TEXT,"
              " mandrins_dia TEXT, champs_manuels TEXT)")
    man = json.dumps(["conditionnement", "tolerance"])
    c.executemany("INSERT INTO of_imports VALUES(?,?,?,?,?)", [
        (1, "Bobine de 550 étiquettes Cartons 21", "Autres cartons", "Tube 1500x25", man),
        (2, "Bobine de 600 étiquettes", "10%", "Tube", man),
        (3, "Cartons de 500 étiquettes", None, None, man)])
    assert reprendre(c) == 1
    l = [tuple(x) for x in c.execute("SELECT * FROM of_imports ORDER BY id")]
    assert l[0] == (1, "Bobine de 550 étiquettes", None, "Tube 1500x25", '["conditionnement"]')
    assert l[1][1:4] == ("Bobine de 600 étiquettes", "10%", "Tube")
    assert l[2][1] == "Cartons de 500 étiquettes"
    assert reprendre(c) == 0


if __name__ == "__main__":
    test_valeurs_relevees(); test_reprise(); test_lecture(); print("OK")
