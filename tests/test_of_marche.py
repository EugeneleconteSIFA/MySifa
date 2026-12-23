"""La ligne de marché RVGI d'un OF. Marchés réels : 798, 792, 795, 794."""
import os, sqlite3, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_D = tempfile.mkdtemp()
os.environ["DB_PATH"] = os.path.join(_D, "essai.sqlite")
os.environ["ERP_MIRROR_DB"] = os.path.join(_D, "miroir.sqlite")
import database  # noqa: F401  (d'abord, toujours)


def miroir(chemin):
    c = sqlite3.connect(chemin)
    c.executescript("""
    CREATE TABLE cdm_entete (id INTEGER, corbeille INTEGER, numero INTEGER, rs TEXT);
    CREATE TABLE cdm_ligne (id INTEGER, corbeille INTEGER, numero INTEGER, ligne INTEGER, code1 TEXT, code2 TEXT, qte INTEGER, cuv TEXT, des1 TEXT, des2 TEXT, des3 TEXT);
    CREATE TABLE fic_ua (corbeille INTEGER, code TEXT, lib1 TEXT, nombre REAL);
    INSERT INTO fic_ua VALUES (0,'11','Mille',1000),(0,'1','Carton',1);""")
    c.executemany("INSERT INTO cdm_entete VALUES (?,?,?,?)", [(1, 0, 798, "ARRIVE"), (2, 0, 792, "TRADIVAL"), (3, 0, 794, "X"), (4, 0, 787, "Y"), (5, 1, 700, "Z")])
    c.executemany("INSERT INTO cdm_ligne VALUES (?,?,?,?,?,?,?,?,?,?,?)", [
        (5145, 0, 798, 1, "1068", "0005", 390000, "11", "Etiquette 68 x 70 mm", None, "Bobine de 5 000 étiquettes"),
        (5149, 0, 798, 3, "1068", "0007", 930000, "11", "Etiquette 68 x 70 mm", None, "Bobine de 5 000 étiquettes"),
        (5150, 1, 798, 4, "1068", "0007", 1, "11", "Supprimée", None, None),
        (5072, 0, 792, 2, "1343", "0006", 600000, "11", "Etiquette 75 x 80 mm", None, None),
        (6000, 0, 794, 1, "1077", "0017", 160, "1", "C5000/Etiquette diam. 70 mm", None, "Bobine de 500 étiquettes."),
        (7001, 0, 787, 1, "95", "0006", 100, "11", "a", None, None), (7002, 0, 787, 2, "95", "0006", 200, "11", "b", None, None),
        (8000, 0, 700, 1, "1068", "0007", 5, "11", "Entête supprimée", None, None)])
    c.commit(); c.close()


def test_marche():
    from app.services.of_marche import marche_de_of as m
    miroir(os.environ["ERP_MIRROR_DB"])
    x = m("Marché 798- L3", "1068/0007 - COHESIO 1")
    assert (x["id"], x["numero"], x["ligne"], x["qte"]) == (5149, 798, 3, 930000), x
    assert m("Reliquat marché 798", "1068/0005")["ligne"] == 1
    # Le produit commande : la ligne 2 du 792 est un autre produit.
    assert m("Marché 792/2 box - 1ere prod", "83/0005") is None
    # Deux lignes du même produit : la ligne citée, sinon rien.
    assert m("Marché 787", "95/0006") is None and m("Marché 787 - ligne 2", "95/0006")["qte"] == 200
    # Vendu en cartons de 5 000 (« C5000/ ») : 800 000 étiquettes, OF 801 000.
    assert m("Marché 794", "1077/0017")["qte"] == 800000
    # Commande client, stock, entête supprimée, produit absent, miroir absent.
    for n, r in (("9933075 - L3", "1068/0007"), ("Stock 1068/0007", "1068/0007"), ("Marché 700", "1068/0007"), ("Marché 798", "")):
        assert m(n, r) is None, n
    os.rename(os.environ["ERP_MIRROR_DB"], os.environ["ERP_MIRROR_DB"] + ".x")
    assert m("Marché 798- L3", "1068/0007") is None


if __name__ == "__main__":
    test_marche()
    print("OK")
