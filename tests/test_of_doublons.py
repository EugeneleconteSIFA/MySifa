"""Un même OF écrit deux fois (22/12/2026). Numéros relevés en production."""
import sys, os, re, tempfile, asyncio
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "essai.sqlite")
import database  # noqa: F401  (d'abord, toujours)
from database import get_db
from app.services import of_doublons as d

LE = "2026-12-22T10:00:00"


def of(conn, numero, ref="621/0002", qte=200000, source=None, **k):
    v = dict(of_numero=numero, reference=ref, qte_etiquettes=qte, source=source, date_import=LE, **k)
    cur = conn.execute("INSERT INTO of_imports (%s) VALUES (%s)" % (",".join(v), ",".join("?" * len(v))), list(v.values()))
    return cur.lastrowid


def vider(conn):
    for t in ("of_imports", "planning_of_links", "planning_entries", "of_numeros_alias",
              "of_doublons_ecartes", "of_doublons_reunis", "produit_documents", "rvgi_rattachements"):
        conn.execute("DELETE FROM " + t)


def test_cle():
    k = d.cle_numero
    for a, b in (("9933031/L1", "9933031 - L1"), ("9933031-L1", "9933031 ligne 1"),
                 ("9933044 + stock", "9933044+stock"), ("9932839, 840, 841 et 842", "9932839,840,841,842"),
                 ("Solde Marché 718-1 + M787", "Solde Marché 718-1+M787"), ("Rel 9932705 - L2", "Rel. 9932705 - L2")):
        assert k(a) == k(b), (a, b)
    for a, b in (("9932056", "Reliquat 9932056"), ("9932980", "9932980 - L12"), ("9932128/L1", "9932128/L1 (2)"),
                 ("9932128/L1-3", "9932128/L1"), ("9933031 - L1", "9933031 - L2"), ("9932128/L1-3", "9932128/L13")):
        assert k(a) != k(b), (a, b)


def test_lecture_pdf():
    from app.routers.of_import import _PATTERNS
    def lire(t):
        m = re.search(_PATTERNS["of_numero"], t, re.IGNORECASE)
        return m.group(1).strip() if m else None
    fin = " Date créa.28/05/2026 Délai client 18/06/2026 Contrôlé\nRéf : 901/0005"
    for n in ("9931953", "9932980 - L12", "Stock 1153/0005", "Marché 792/2 box - 1ere prod",
              "9932839, 840, 841 et 842", "9933044+stock"):
        assert lire("OF n° " + n + fin) == n
    assert lire("OF n°" + fin) is None
    assert lire("Date créa. Délai client\nOF n° Contrôlé\nRéf : Format :") is None
    assert lire("OF : 9931953\nRéf : 1") == "9931953"


def _paires(conn):
    n = {r["id"]: r["of_numero"] for r in conn.execute("SELECT id, of_numero FROM of_imports")}
    return {(n[p["a"]], n[p["b"]]) for p in d.paires(conn)}


def test_paires():
    with get_db() as c:
        vider(c)
        of(c, "9933031/L1", source="mysifa"); of(c, "9933031 - L1", "621/0002 - COHESIO 1", source="access")
        of(c, "9932980", "954/0110", 784000); of(c, "9932980 - L12", "9932980 - L12", 784000, "access",
                                                 format="954/0110 - COHESIO 1")
        # Mêmes produit et quantité, autre affaire.
        of(c, "9932998", "245/0123", 5000); of(c, "9933000", "245/0123", 5000, "access")
        # Même commande, lignes ou produits différents.
        of(c, "9932500 - L1", "1/0001", 10); of(c, "9932500 - L2", "1/0001", 10, "access")
        of(c, "9932600", "1/0002", 10); of(c, "9932600", "1/0003", 10, "access")
        # Second OF voulu, reliquat, deux OF d'Access, affaire close.
        of(c, "9932700/L1", "1/0004", 10); of(c, "9932700/L1 (2)", "1/0004", 10)
        of(c, "9932800", "1/0005", 10); of(c, "Reliquat 9932800", "1/0005", 10, "access")
        of(c, "9930906", "1/0006", 10, "access"); of(c, "9930906.", "1/0006", 10, "access")
        of(c, "9932900", "1/0007", 10, termine=1); of(c, "9932900 - L1", "1/0007", 10, "access", termine=1)
        # Sans numéro : il faut le même délai, écrit autrement.
        of(c, None, "1/0008", 10, delai_client="05/01/2027")
        of(c, "Stock Cdes", "1/0008", 10, "access", delai_client="2027-01-05T00:00:00")
        of(c, None, "1/0009", 10, delai_client="05/01/2027"); of(c, "Stock B", "1/0009", 10, "access")
        assert _paires(c) == {("9933031/L1", "9933031 - L1"), ("9932980", "9932980 - L12"), (None, "Stock Cdes")}
        c.rollback()


def test_trouver():
    with get_db() as c:
        vider(c)
        a = of(c, "9933031/L1", source="mysifa")
        ids = lambda *x, **k: [r["id"] for r in d.trouver_of(c, *x, **k)]
        assert ids("9933031 - L1") == [a]
        assert ids("9933031 - L1", "621/0002 - COHESIO 1", depuis_access=True) == [a]
        assert ids("9933031 - L1", "621/0013") == []
        assert ids("9933031") == [] and ids("Reliquat 9933031/L1") == []
        b = of(c, "9930906", "1/0006", source="access")
        assert ids("9930906.", "1/0006", depuis_access=True) == []
        assert ids("9930906.", "1/0006") == [b]
        c.rollback()


def test_reunir():
    with get_db() as c:
        vider(c)
        g = of(c, "9932980", "954/0110", 784000, matiere="VELIN", champs_manuels='["matiere"]')
        r = of(c, "9932980 - L12", "954/0110 - COHESIO 1", 784000, "access", matiere="THERMIQUE", laize=440,
               termine=1, termine_par="Access", consommation_quantite=780000, pdf_filename="a.pdf", imported_by="Zoé")
        for pe, liens in ((1, [(g, 0)]), (2, [(r, 0)]), (3, [(g, 1), (r, 0)])):
            c.execute("INSERT INTO planning_entries (id, machine_id, reference, statut, position) VALUES (?,1,?,'attente',?)",
                      (pe, "D%d" % pe, pe))
            for o, pos in liens:
                c.execute("INSERT INTO planning_of_links (planning_entry_id, of_import_id, position) VALUES (?,?,?)", (pe, o, pos))
        c.execute("INSERT INTO rvgi_rattachements (objet, objet_id, piece, numero, ligne, cree_le) VALUES ('of',?,'commande','9932980',12,?)", (g, LE))
        c.execute("INSERT INTO rvgi_rattachements (objet, objet_id, piece, numero, ligne, cree_le) VALUES ('of',?,'commande','9932980',12,?)", (r, LE))
        res = d.reunir(c, g, r, "Essai", LE)
        assert res["of_numero"] == "9932980 - L12" and res["pdf_a_archiver"] is None
        o = dict(c.execute("SELECT * FROM of_imports WHERE id=?", (g,)).fetchone())
        assert (o["matiere"], o["laize"], float(o["consommation_quantite"]), o["termine"], o["termine_par"], o["pdf_filename"]) \
            == ("VELIN", 440, 780000, 1, "Access", "a.pdf")
        assert "laize" not in (o["champs_manuels"] or "")
        assert c.execute("SELECT COUNT(*) FROM of_imports").fetchone()[0] == 1
        assert [tuple(x) for x in c.execute("SELECT planning_entry_id, of_import_id, position FROM planning_of_links ORDER BY 1")] \
            == [(1, g, 0), (2, g, 0), (3, g, 0)]
        assert {x[0] for x in c.execute("SELECT of_import_id FROM planning_entries")} == {g}
        assert [x[0] for x in c.execute("SELECT objet_id FROM rvgi_rattachements WHERE objet='of'")] == [g]
        assert "THERMIQUE" in c.execute("SELECT retire_json FROM of_doublons_reunis").fetchone()[0]
        # L'un ou l'autre numéro mène désormais à l'OF gardé.
        for n in ("9932980", "9932980 - L12", "9932980/L12"):
            assert [x["id"] for x in d.trouver_of(c, n, "954/0110", depuis_access=True)] == [g], n
        c.rollback()


def test_reunir_numeros_sans_rapport():
    with get_db() as c:
        vider(c)
        g, r = of(c, "9932777 - L4"), of(c, "99327777 - L4", source="access")
        assert d.reunir(c, g, r, None, LE)["of_numero"] == "9932777 - L4"
        assert [x["id"] for x in d.trouver_of(c, "99327777 - L4", depuis_access=True)] == [g]
        c.rollback()


def test_origine():
    o = lambda **k: d.origine(k)
    assert o(source="access", imported_by="access_bridge") == "Créé dans Access"
    assert o(source="mysifa", imported_by="Zoé") == "Créé dans MySifa par Zoé"
    assert o(source=None, imported_by="Zoé", pdf_filename="a.pdf") == "PDF importé par Zoé"
    assert o(source="access", imported_by="access_bridge", pdf_filename="a.pdf") == "Créé dans Access"


def _pousser(**k):
    from unittest.mock import patch
    from app.routers import api_bridge as b
    with patch.object(b, "_require_scope"):
        f = b.push_of
        r = f(b.OFPushIn(**k), x_api_key="essai")
    return asyncio.run(r) if asyncio.iscoroutine(r) else r


def test_pont_ne_recree_pas():
    with get_db() as c:
        vider(c)
        a = of(c, "9933031/L1", source="mysifa", champs_manuels='["qte_etiquettes"]'); c.commit()
    _pousser(numero_of="9933031 - L1", reference="621/0002 - COHESIO 1", qte_etiquettes=200000)
    with get_db() as c:
        assert [tuple(x) for x in c.execute("SELECT id, of_numero FROM of_imports")] == [(a, "9933031/L1")]
        b = of(c, "9932980", "954/0110", 5); r = of(c, "9932980 - L12", "954/0110", 5, "access")
        d.reunir(c, b, r, None, LE); c.commit()
    _pousser(numero_of="9932980 - L12", reference="954/0110 - COHESIO 1", qte_etiquettes=5)
    _pousser(numero_of="9933500", reference="1/0001", qte_etiquettes=5)
    with get_db() as c:
        assert c.execute("SELECT COUNT(*) FROM of_imports").fetchone()[0] == 3


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f()
    print("OK")
