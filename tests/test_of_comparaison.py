"""Test MySifa / Access : Access a le dernier mot, la saisie MySifa est gardée.
Valeurs relevées en production (9932891/L1, stock 601-0155)."""
import sys, os, tempfile, asyncio, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "essai.sqlite")
import database  # noqa: F401  (d'abord, toujours)
import config
from database import get_db
from app.services import of_comparaison as cmp
from app.services.of_doublons import reunir
from app.routers import api_bridge, of_import

api_bridge._require_scope = lambda *a, **k: None
LE = "2026-12-23T10:00:00"


def vider():
    with get_db() as c:
        for t in ("of_imports", "of_comparaisons_access", "documents_valeurs_historique", "of_numeros_alias", "access_brut"):
            c.execute("DELETE FROM " + t)
        c.commit()


def creer(**k):
    v = dict(dict(of_numero="9932891/L1", reference="954/0100", format="Rond de 50 mm", machine="COHESIO 1", laize=510.0,
                  matiere="Couché", matiere_ref_id=7, qte_etiquettes=2169000, metrage=12856, source="mysifa", valide=1,
                  date_import=LE), **k)
    v.setdefault("champs_manuels", json.dumps([c for c in v if v[c] is not None]))
    with get_db() as c:
        i = c.execute("INSERT INTO of_imports (%s) VALUES (%s)" % (",".join(v), ",".join("?" * len(v))), list(v.values())).lastrowid
        c.commit()
    return i


def pousser(**k):
    b = dict(dict(numero_of="9932891 - L1", reference="954/0100 - COHESIO 1", format="954/0100 - COHESIO 1", machine="COHESIO 1",
                  laize=500.0, matiere="COUCHE", qte_etiquettes=2169000, metrage=12855.66, nb_tubes=14, nb_cartons=0,
                  enrich_if_exists=True, refresh_access_fields=True), **k)
    return api_bridge.push_of(api_bridge.OFPushIn(**b), x_api_key="x")


def lire(i):
    with get_db() as c:
        return dict(c.execute("SELECT * FROM of_imports WHERE id=?", (i,)).fetchone()), cmp.comparaison(c, i)


def test_access_a_le_dernier_mot():
    vider(); i = creer(nb_cartons=67)
    r = pousser()
    assert not r["inserted"] and r["id"] == i and r["reason"] == "refreshed"
    o, x = lire(i)
    assert o["laize"] == 500 and o["nb_tubes"] == 14 and o["valide"] == 0
    # Ni arrondi, ni nom technique, ni zéro d'Access, ni casse.
    assert (o["metrage"], o["format"], o["reference"], o["nb_cartons"], o["matiere"], o["matiere_ref_id"]) == \
        (12856, "Rond de 50 mm", "954/0100", 67, "Couché", 7)
    assert [(e["champ"], e["mysifa"], e["access"], e["genre"]) for e in x["ecarts"]] == \
        [("laize", 510.0, 500.0, "corrige"), ("nb_tubes", None, 14, "rempli")]
    # Second passage identique : rien ne bouge, la saisie d'origine reste.
    pousser(); assert lire(i)[1]["ecarts"] == x["ecarts"]
    # Access change plus tard une valeur que MySifa avait juste : pas une erreur.
    pousser(qte_etiquettes=2000000)
    o, y = lire(i)
    assert o["qte_etiquettes"] == 2000000 and y["ecarts"] == x["ecarts"]


def test_matiere_differente_detache_le_stock():
    vider(); i = creer(); pousser(matiere="VELIN 70G")
    o, _ = lire(i); assert o["matiere"] == "VELIN 70G" and o["matiere_ref_id"] is None
    vider(); i = creer(); pousser(matiere="COUCHE ENLEVABLE R400")
    o, _ = lire(i); assert o["matiere"] == "COUCHE ENLEVABLE R400" and o["matiere_ref_id"] == 7


def test_autre_produit_et_autres_sources():
    vider(); i = creer(of_numero="9932170"); pousser(numero_of="9932170", reference="1/0001", format="1/0001", laize=440)
    o, x = lire(i); assert o["laize"] == 510 and x["ecarts"][0]["genre"] == "produit"
    # OF lu dans un PDF : la version d'Access est plus récente que le papier.
    # Rien à comparer, il n'a pas été saisi dans MySifa.
    vider(); i = creer(source=None, pdf_filename="a.pdf", nb_cartons=67); pousser()
    o, x = lire(i); assert (o["laize"], o["nb_cartons"], o["format"], x) == (500, 67, "Rond de 50 mm", None)
    # Produit : il ne bouge plus.
    vider(); i = creer(source=None, pdf_filename="a.pdf", termine=1); pousser()
    assert lire(i)[0]["laize"] == 510
    # Access arrêté : MySifa reprend la main.
    config.OF_ACCESS_FAIT_FOI = False
    try:
        vider(); i = creer(); pousser(); assert lire(i)[0]["laize"] == 510
    finally:
        config.OF_ACCESS_FAIT_FOI = True


def test_cases_deja_comblees_par_le_pont():
    vider(); i = creer(nb_tubes=14)
    with get_db() as c:
        c.execute("INSERT INTO documents_valeurs_historique (table_nom,doc_id,champ,avant,apres,origine,at) "
                  "VALUES ('of_imports',?,'nb_tubes',NULL,'14','access_bridge',?)", (i, LE)); c.commit()
    pousser(); assert ("nb_tubes", "rempli") in [(e["champ"], e["genre"]) for e in lire(i)[1]["ecarts"]]


def test_reunion_puis_bilan():
    vider(); a = creer(); b = creer(of_numero="9932891 - L1", source="access", imported_by="access_bridge", laize=500.0, nb_tubes=14)
    with get_db() as c:
        reunir(c, b, a, "Zoé", LE); c.commit()
    assert [e["champ"] for e in lire(b)[1]["ecarts"]] == ["laize", "nb_tubes"]
    pousser(); assert [e["champ"] for e in lire(b)[1]["ecarts"]] == ["laize", "nb_tubes"]
    creer(of_numero="Marché 1")
    with get_db() as c:
        x = cmp.bilan(c)
    assert (x["compares"], x["identiques"], x["en_attente"], len(x["ofs"])) == (1, 0, 1, 1)


class _Req:
    def __init__(self, b): self._b = b
    async def json(self): return self._b


def _creation(**autres):
    of_import._require_of_access = lambda r: {"id": 1, "nom": "Zoé"}
    of_import.log_action = lambda **kw: None
    with get_db() as c:
        c.execute("INSERT OR IGNORE INTO fiches_techniques (reference, date_import) VALUES ('954/0100', ?)", (LE,))
        f = c.execute("SELECT id FROM fiches_techniques WHERE reference='954/0100'").fetchone()[0]
        c.commit()
    b = dict(dict(of_numero="9932891/L1", reference="954/0100", format="Rond de 50 mm", laize=510, qte_etiquettes=2169000,
                  conditionnement="Bobine de 1 000", outil_1_numero="1986-P", fiche_id=f, forcer_motif="essai de creation"), **autres)
    return asyncio.run(of_import.create_of(_Req(b)))


def test_cree_dans_access_d_abord():
    """Rien n'est demandé à l'ADV : la saisie rejoint l'OF d'Access."""
    vider(); pousser()
    with get_db() as c:
        o = cmp.of_access_a_completer(c, "9932891/L1", "954/0100", 2169000)
        assert o and cmp.of_access_a_completer(c, "9932891/L1", "954/0101", 2169000) is None
        assert cmp.of_access_a_completer(c, "9932891/L1", "954/0100", 5000) is None
    r = _creation()
    assert r["id"] == o["id"] and r["of_numero"] == "9932891 - L1"
    l, x = lire(o["id"])
    assert (l["laize"], l["format"], l["reference"], l["conditionnement"], l["outil_1_numero"]) == \
        (500, "Rond de 50 mm", "954/0100", "Bobine de 1 000", "1986-P")
    assert ("laize", "corrige") in [(e["champ"], e["genre"]) for e in x["ecarts"]]
    assert "qte_etiquettes" in [e["champ"] for e in x["autres"]]
    n = x["ecarts"]; pousser()
    l, x = lire(o["id"]); assert x["ecarts"] == n and l["format"] == "Rond de 50 mm" and l["conditionnement"]
    with get_db() as c:
        assert c.execute("SELECT COUNT(*) FROM of_imports").fetchone()[0] == 1
        assert cmp.of_access_a_completer(c, "9932891/L1", "954/0100", 2169000) is None


def test_second_of_a_quantite_differente_est_signale():
    from app.services.of_doublons import paires, paires_sures
    vider(); a = creer(of_numero="9932891 - L1", source="access"); b = creer(of_numero="9932891/L1 (2)", qte_etiquettes=5000)
    with get_db() as c:
        assert paires(c) == [{"a": a, "b": b}] and paires_sures(c) == []


def test_adv_jamais_bloquee_par_un_of_d_access():
    """« Marché 798- L3 » / « Marché 798 - L3 » (23/12/2026) : la création était refusée."""
    from app.services.of_doublons import paires
    # Autre quantité : second OF, signalé.
    for ecrit in ("Marché 798- L3", "Marché 798 - L3"):
        vider(); a = pousser(numero_of="Marché 798 - L3", qte_etiquettes=945000)["id"]
        r = _creation(of_numero=ecrit, qte_etiquettes=450000)
        assert r["id"] != a and r["of_numero"] == ecrit + " (2)"
        with get_db() as c:
            assert paires(c) == [{"a": a, "b": r["id"]}]
        assert _creation(of_numero=ecrit, qte_etiquettes=200000)["of_numero"] == ecrit + " (3)"
        # La même saisie deux fois reste refusée.
        try:
            _creation(of_numero=ecrit + " (2)", qte_etiquettes=450000); assert False, "aurait dû refuser"
        except Exception as e:
            assert getattr(e, "status_code", 0) == 409, e
    # Quantité du marché, arrondie au carton par Access (Marché 798 : 1 à 8 %).
    vider(); a = pousser(numero_of="Marché 798 - L1", qte_etiquettes=420000)["id"]
    assert _creation(of_numero="Marché 798- L1", qte_etiquettes=390000)["id"] == a
    o, x = lire(a)
    assert o["qte_etiquettes"] == 420000 and ("qte_etiquettes", 390000) in [(e["champ"], e["mysifa"]) for e in x["ecarts"]]
    # Quantité pas encore saisie : le même OF.
    vider(); a = pousser(numero_of="Marché 798 - L3", qte_etiquettes=945000)["id"]
    r = _creation(of_numero="Marché 798- L3", qte_etiquettes=None)
    assert r["id"] == a and lire(a)[0]["qte_etiquettes"] == 945000


def test_comparaison_reservee_aux_superadmins():
    from fastapi import HTTPException
    vider(); i = creer(); pousser()
    vrai = of_import.require_superadmin
    def refuse(r): raise HTTPException(status_code=403)
    try:
        of_import.require_superadmin = refuse
        for f in (lambda: of_import.comparaison_access(i, None),):
            try:
                f(); assert False, "aurait dû refuser"
            except HTTPException as e:
                assert e.status_code == 403
        of_import.require_superadmin = lambda r: {"role": "superadmin"}
        assert of_import.comparaison_access(i, None)["ecarts"][0]["champ"] == "laize"
    finally:
        of_import.require_superadmin = vrai


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f(); print("ok", k)
    print("OK")
