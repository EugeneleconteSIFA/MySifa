"""Le sélecteur dit pourquoi une commande n'apparaît pas. Cas réels du 23/12/2026."""
import os, sqlite3, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_D = tempfile.mkdtemp()
os.environ["DB_PATH"] = os.path.join(_D, "essai.sqlite")
os.environ["ERP_MIRROR_DB"] = os.path.join(_D, "miroir.sqlite")
import database  # noqa: F401  (d'abord, toujours)


def miroir(chemin):
    c = sqlite3.connect(chemin)
    c.executescript("""
    CREATE TABLE cde_entete (id INTEGER, corbeille INTEGER, numero INTEGER, rs TEXT, amjc TEXT);
    CREATE TABLE cde_ligne (id INTEGER, corbeille INTEGER, numero INTEGER, ligne INTEGER, lpos INTEGER, code1 TEXT, code2 TEXT,
      des1 TEXT, des2 TEXT, des3 TEXT, qte INTEGER, qtep INTEGER, amje TEXT, vref TEXT, cuv TEXT);""")
    c.executemany("INSERT INTO cde_entete VALUES (?,?,?,?,'20261215')",
                  [(1, 0, 9933089, "ALPHA"), (2, 0, 9933104, "BETA"), (3, 1, 9933100, "GAMMA"), (4, 0, 9933101, "DELTA")])
    c.executemany("INSERT INTO cde_ligne VALUES (?,?,?,?,?,?,?,'Etiquette',NULL,NULL,1000,0,'20270105',NULL,'11')", [
        (1, 0, 9933089, 1, 2, "1068", "0005"), (2, 0, 9933104, 1, 0, "931", "0002"),
        (3, 0, 9933075, 1, 0, "1068", "0005"), (4, 0, 9933100, 2, 0, "95", "0006")])
    c.commit(); c.close()


def test_raisons():
    from app.services import rvgi_rattachement as ratt
    miroir(os.environ["ERP_MIRROR_DB"])

    def dire(q, ouvertes=True):
        g = ratt.chercher_commandes(q, ouvertes_seulement=ouvertes)
        r = ratt.commandes_introuvables(q, [x["numero"] for x in g], ouvertes)
        return [x["numero"] for x in g], {x["numero"]: x["raison"] for x in r["introuvables"]}, r["soldees"]

    assert dire("9933089") == ([], {"9933089": "soldee"}, False)
    assert dire("9933089", False) == (["9933089"], {}, False)
    # Entête disparue (9933075) ou à la corbeille : jamais proposée.
    assert dire("9933075 - L5") == ([], {"9933075": "supprimee"}, False)
    assert dire("9933100", False) == ([], {"9933100": "supprimee"}, False)
    assert dire("9933101")[1] == {"9933101": "sans_ligne"}
    assert dire("9933999")[1] == {"9933999": "absente"}
    # Une partie seulement s'affiche : ce qui manque est dit aussi.
    assert dire("9933104+089") == (["9933104"], {"9933089": "soldee"}, False)
    # « ligne 12 » n'est pas la commande 9933112.
    assert dire("9933104 ligne 12") == (["9933104"], {}, False)
    # Par client ou article : rien d'ouvert, mais des soldées.
    assert dire("ALPHA") == ([], {}, True) and dire("1068/0005") == ([], {}, True)
    assert dire("BETA") == (["9933104"], {}, False) and dire("inconnu") == ([], {}, False)


if __name__ == "__main__":
    test_raisons()
    print("OK")
