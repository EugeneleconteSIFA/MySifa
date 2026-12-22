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


def test_access_complete_le_pdf_deja_importe():
    pdf = dict(delai_client="08/01/2027", imported_by="Zoé", pdf_filename="a.pdf")
    def cas(numero_pdf, numero_access, ref="954/0110 - COHESIO 1", qte=784000, delai="2027-01-08", extra=()):
        with get_db() as c:
            vider(c); c.execute("DELETE FROM access_brut")
            of(c, numero_pdf, "954/0110", 784000, champs_manuels='["of_numero"]', **pdf)
            for n, k in extra:
                of(c, n, "954/0110", 784000, **k)
            c.commit(); avant = c.execute("SELECT COUNT(*) FROM of_imports").fetchone()[0]
        _pousser(numero_of=numero_access, reference=ref, qte_etiquettes=qte, delai_client=delai)
        with get_db() as c:
            l = [r[0] for r in c.execute("SELECT of_numero FROM of_imports ORDER BY id")]
        return "complété" if len(l) == avant and l[0] == numero_access else "créé"
    assert cas("9932980", "9932980 - L12") == "complété"
    assert cas(None, "Marché 770 - L1", "Marché 770 - L1") == "créé"      # produit inconnu
    assert cas(None, "Marché 770 - L1") == "complété"
    assert cas("9932980", "9932980 - L12", ref="954/0111") == "créé"
    assert cas("9932980", "9932980 - L12", qte=5) == "créé"
    assert cas("9932980", "9932980 - L12", delai="2027-01-09") == "créé"
    assert cas("9932980", "9932980 - L12", delai=None) == "créé"
    assert cas("9932980", "Reliquat 9932980") == "créé"
    assert cas("9932980", "9932980 (2)") == "créé"
    assert cas("9932980 - L1", "9932980 - L2") == "créé"
    assert cas("9932980", "9932980 - L12", extra=[(None, pdf)]) == "créé"  # deux candidats
    # Déjà connu d'Access sous son propre numéro.
    with get_db() as c:
        vider(c); of(c, "9932980", "954/0110", 784000, **pdf)
        c.execute("INSERT INTO access_brut (source, cle, donnees, recu_le) VALUES ('of','9932980','{}',?)", (LE,))
        assert d.adoptable_par_access(c, "9932980 - L12", "954/0110", None, 784000, "2027-01-08") is None
        c.rollback()


def test_a_relire():
    with get_db() as c:
        vider(c)
        a = of(c, "9932980", "1/0001", 10)
        for i, ref in enumerate(("9932980 - L12", "9932980 - L8", "9932980")):
            c.execute("INSERT INTO planning_entries (id, machine_id, reference, statut, position, of_import_id) "
                      "VALUES (?,1,?,'attente',?,?)", (i + 1, ref, i, a))
        assert d.dossiers_autre_ligne(c, a, "9932980 - L12") == ["9932980 - L8"]
        assert d.dossiers_autre_ligne(c, a, "9932980") == []
        c.rollback()
    assert not d.autre_machine("COHESIO 1", "Cohésio 1") and not d.autre_machine(None, "DSI")
    assert d.autre_machine("COHESIO 1", "COHESIO 2")
    for a, b, meme in ((19.8, 19.757, True), (8435, 8434.5, True), (106.0, 106.3625, True), (22.0, 19.0, False),
                       (24231, 19385.08, False), (63.1, 50.48, False), (5, 6, False)):
        assert d._meme_arrondi(a, b) is meme, (a, b)


def test_paires_sures():
    h = dict(delai_client="08/01/2027", imported_by="Zoé", pdf_filename="a.pdf")
    p = dict(source="access", imported_by="access_bridge", delai_client="2027-01-08")
    with get_db() as c:
        vider(c)
        a, b = of(c, "9932980", "1/0001", 10, **h), of(c, "9932980 - L12", "1/0001", 10, **p)
        of(c, "9932981", "1/0002", 10, **h); of(c, "9932981 - L1", "1/0002", 10, **dict(p, delai_client=None))
        of(c, "9932982", "1/0003", 10, **h); of(c, "9932982", "1/0003", 10, **h); of(c, "9932982 - L1", "1/0003", 10, **p)
        of(c, "Marché 792/2", "1/0004", 10, **h); of(c, "Marché 797/2", "1/0004", 10, **p)
        assert [(x["a"]["id"], x["b"]["id"]) for x in d.paires_sures(c)] == [(a, b)]
        x = d.paires_sures(c)[0]
        e = d.ecarts(x["a"], x["b"])
        assert not e["perdus"] and not any(k.startswith("_") for k in e["repris"])
        c.rollback()


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f()
    print("OK")
