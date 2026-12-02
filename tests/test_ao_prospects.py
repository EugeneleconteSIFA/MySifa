"""
MyAO › Prospects fournisseurs : ce que la section doit garantir.

- la migration crée tables et référentiel, seed les 32 fiches du salon, et se
  rejoue sans doublon ni écrasement d'une fiche corrigée à la main ;
- une fiche proposée par l'IA est nettoyée avant d'entrer en base : domaine
  inconnu ramené au référentiel, coordonnées hors bornes vidées, sources non
  web retirées, contacts regroupés ;
- la recherche IA reprend après `pause_turn`, rend la fiche passée à
  `proposer_fiche` et y ajoute les pages réellement lues ; sans clé, un
  message lisible, jamais une exception brute ;
- l'API : création, doublon (nom, pays) refusé, statut « contacté » daté,
  brouillon validé, conversion en fournisseur avec lien conservé, domaine
  utilisé non supprimable, email de repli sans clé.

Lancer : python3 tests/test_ao_prospects.py
"""
import _base_temporaire  # noqa: F401  — base jetable, avant tout le reste

import importlib.util
import json
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))


def _charger(nom, chemin):
    spec = importlib.util.spec_from_file_location(nom, chemin)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


MIG = _charger("mig_prospects", RACINE / "app/core/migrations/2026_11_30_prospects_fournisseurs.py")
MIG2 = _charger("mig_prospects_suivi", RACINE / "app/core/migrations/2026_12_01_prospects_suivi.py")


def test_migration_seed_et_rejeu():
    conn = sqlite3.connect(":memory:")
    MIG.appliquer(conn)
    assert conn.execute("SELECT COUNT(*) FROM prospects").fetchone()[0] == 32
    assert conn.execute("SELECT COUNT(*) FROM prospect_domaines").fetchone()[0] == 6
    # Homonymes distincts : même groupe, deux entités.
    villes = {r[0] for r in conn.execute("SELECT ville FROM prospects WHERE nom LIKE 'Soontomax%'")}
    assert villes == {"Taishan", "Shanghai"}
    # Une fiche corrigée à la main n'est pas écrasée par le rejeu.
    conn.execute("UPDATE prospects SET activite='corrigé' WHERE nom='Lecta'")
    MIG.appliquer(conn)
    assert conn.execute("SELECT COUNT(*) FROM prospects").fetchone()[0] == 32
    assert conn.execute("SELECT activite FROM prospects WHERE nom='Lecta'").fetchone()[0] == "corrigé"
    # Chaque fiche a un domaine du référentiel, des coordonnées et un pays codé.
    codes = {r[0] for r in conn.execute("SELECT code FROM prospect_domaines")}
    for dom, lat, lon, cp in conn.execute("SELECT domaine_code, lat, lon, code_pays FROM prospects"):
        assert dom in codes and lat is not None and lon is not None and len(cp) == 2


import database  # noqa: E402  — après la base jetable
from app.services import prospects_ia as pia  # noqa: E402


def test_normaliser_fiche():
    f = pia.normaliser_fiche({
        "nom": "  Acme  ", "domaine_code": "inconnu", "lat": 120, "lon": "4.5",
        "site_web": "acme.example", "confiance": "certaine", "langue": "xx",
        "emails": ["a@acme.example"], "personnes": [{"nom": "Li", "fonction": "Ventes"}, {"fonction": "sans nom"}],
        "sources": ["https://acme.example/a", "ftp://x", {"url": "javascript:alert(1)"}],
        "catalogue": "Papier, Film",
    }, ["complexe_adhesif", "papier"])
    assert f["nom"] == "Acme"
    assert f["domaine_code"] == "complexe_adhesif"
    assert f["lat"] is None and f["lon"] == 4.5
    assert f["site_web"] == "https://acme.example"
    assert f["confiance"] == "moyenne" and f["langue"] == "en"
    assert f["contacts"]["emails"] == ["a@acme.example"]
    assert [p["nom"] for p in f["contacts"]["personnes"]] == ["Li"]
    assert [s["url"] for s in f["sources"]] == ["https://acme.example/a"]
    assert f["catalogue"] == ["Papier", "Film"]


def _bloc(**kw):
    return SimpleNamespace(**kw)


class _FauxClient:
    """Rend `pause_turn` (recherche serveur interrompue), puis la fiche."""

    def __init__(self):
        self.appels = []
        self.messages = self

    def create(self, **kw):
        self.appels.append(kw)
        usage = SimpleNamespace(input_tokens=10, output_tokens=5, cache_read_input_tokens=0, cache_creation_input_tokens=0)
        if len(self.appels) == 1:
            return SimpleNamespace(stop_reason="pause_turn", model="m", usage=usage, content=[
                _bloc(type="web_search_tool_result", content=[_bloc(url="https://acme.example/", title="Acme")]),
            ])
        return SimpleNamespace(stop_reason="tool_use", model="m", usage=usage, content=[
            _bloc(type="web_fetch_tool_result", content=_bloc(url="https://acme.example/contact")),
            _bloc(type="tool_use", name="proposer_fiche", id="t1", input={
                "nom": "Acme Labels", "pays": "Chine", "code_pays": "cn", "ville": "Ningbo",
                "domaine_code": "papier", "activite": "Papiers couchés.", "confiance": "haute",
                "incertitudes": "", "sources": [{"url": "https://acme.example/", "titre": "Site"}]}),
        ])


def test_recherche_reprend_apres_pause():
    faux = _FauxClient()
    with patch.object(pia, "_client", return_value=faux):
        f = pia.rechercher_societe("Acme", [{"code": "papier", "libelle": "Papier"}], "Ningbo")
    assert len(faux.appels) == 2
    # Le second appel renvoie le tour interrompu tel quel.
    assert faux.appels[1]["messages"][-1]["role"] == "assistant"
    assert f["nom"] == "Acme Labels" and f["code_pays"] == "CN"
    urls = [s["url"] for s in f["sources"]]
    assert urls[0] == "https://acme.example/" and "https://acme.example/contact" in urls
    assert len(urls) == len(set(urls))
    outils = {o.get("name") for o in faux.appels[0]["tools"]}
    assert {"web_search", "web_fetch", "proposer_fiche"} <= outils


def test_lecture_document():
    faux = _FauxClient()
    with patch.object(pia, "_client", return_value=faux):
        f = pia.lire_document(b"%PDF-1.4", "application/pdf", [{"code": "papier", "libelle": "Papier"}], "plaquette.pdf")
    contenu = faux.appels[0]["messages"][0]["content"]
    assert contenu[0]["type"] == "document" and contenu[0]["source"]["media_type"] == "application/pdf"
    assert "plaquette.pdf" in contenu[1]["text"] and f["nom"] == "Acme Labels"
    with patch.object(pia, "_client", return_value=faux):
        try:
            pia.lire_document(b"x", "text/html", [])
        except pia.ErreurProspectIA:
            pass
        else:
            raise AssertionError("format refusé attendu")


def test_recherche_sans_cle():
    with patch.object(pia, "_client", return_value=None):
        try:
            pia.rechercher_societe("Acme", [{"code": "papier", "libelle": "Papier"}])
        except pia.ErreurProspectIA as e:
            assert "ANTHROPIC_API_KEY" in str(e)
        else:
            raise AssertionError("erreur attendue")


# ── API ────────────────────────────────────────────────────────────────

USER = {"id": 1, "nom": "Essai Direction", "email": "essai@exemple.test", "role": "direction"}


def _client():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.routers import ao_prospects
    app = FastAPI()
    app.include_router(ao_prospects.router)
    return TestClient(app, raise_server_exceptions=True)


def test_api_parcours():
    cli = _client()
    with patch("app.routers.ao_prospects.get_current_user", return_value=dict(USER)), \
            patch.object(pia, "_client", return_value=None):
        d = cli.get("/api/ao/prospects").json()
        assert len(d["prospects"]) == 32 and len(d["domaines"]) == 6 and d["statuts"]

        r = cli.post("/api/ao/prospects", json={"nom": "Essai Papier", "pays": "Italie", "ville": "Vérone",
                                               "lat": 45.4, "lon": 11.0, "domaine_code": "papier",
                                               "emails": ["ventes@essai.example"]})
        assert r.status_code == 200, r.text
        p = r.json()
        assert p["contacts"]["emails"] == ["ventes@essai.example"] and p["origine"] == "manuel"
        assert cli.post("/api/ao/prospects", json={"nom": "Essai Papier", "pays": "Italie"}).status_code == 409

        r = cli.patch(f"/api/ao/prospects/{p['id']}/statut", json={"statut": "contacte"}).json()
        assert r["statut"] == "contacte" and r["contacte_le"]
        assert cli.patch(f"/api/ao/prospects/{p['id']}/statut", json={"statut": "inconnu"}).status_code == 400

        # Email sans clé : modèle de repli, adressé au contact connu.
        m = cli.post(f"/api/ao/prospects/{p['id']}/email", json={"langue": "fr"}).json()
        assert m["ia"] is False and m["a"] == ["ventes@essai.example"] and "Essai Direction" in m["corps"]

        # Conversion : entrée du carnet créée et liée.
        c = cli.post(f"/api/ao/prospects/{p['id']}/convertir", json={}).json()
        assert c["statut"] == "converti" and c["fournisseur_id"] and c["fournisseur_nom"] == "Essai Papier"
        assert cli.post(f"/api/ao/prospects/{p['id']}/convertir", json={}).status_code == 409

        # Brouillon validé : la fiche entre en base, le brouillon est clos.
        with database.get_db() as conn:
            cur = conn.execute("INSERT INTO prospect_brouillons (requete, statut, fiche) VALUES ('X', 'pret', ?)",
                               (json.dumps({"nom": "Brouillon SA", "pays": "Inde"}),))
            conn.commit()
            bid = cur.lastrowid
        b = cli.get(f"/api/ao/prospects/brouillons/{bid}").json()
        assert b["fiche"]["nom"] == "Brouillon SA"
        n = cli.post("/api/ao/prospects", json={**b["fiche"], "brouillon_id": bid}).json()
        assert n["origine"] == "ia"
        assert cli.get(f"/api/ao/prospects/brouillons/{bid}").json()["statut"] == "valide"

        # Domaine : couleur contrôlée, domaine utilisé non supprimable.
        assert cli.post("/api/ao/prospects/domaines", json={"libelle": "Encres", "couleur": "rouge"}).status_code == 400
        doms = cli.post("/api/ao/prospects/domaines", json={"libelle": "Encres", "couleur": "#112233"}).json()
        enc = next(x for x in doms if x["libelle"] == "Encres")
        papier = next(x for x in doms if x["code"] == "papier")
        assert cli.delete(f"/api/ao/prospects/domaines/{papier['id']}").status_code == 409
        assert cli.delete(f"/api/ao/prospects/domaines/{enc['id']}").status_code == 200

        assert cli.delete(f"/api/ao/prospects/{n['id']}").status_code == 200
        assert cli.get(f"/api/ao/prospects/{n['id']}").status_code == 404


def test_migration_suivi():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    MIG.appliquer(conn)
    conn.execute("UPDATE prospects SET statut='en_discussion' WHERE nom='Lecta'")
    MIG2.appliquer(conn)
    MIG2.appliquer(conn)
    roles = {r["role"] for r in conn.execute("SELECT role FROM prospect_statuts") if r["role"]}
    assert roles == {"initial", "contacte", "converti", "ecarte"}
    assert conn.execute("SELECT statut FROM prospects WHERE nom='Lecta'").fetchone()[0] == "contacte"
    assert "relance_le" in {r[1] for r in conn.execute("PRAGMA table_info(prospects)")}


def test_api_suivi():
    cli = _client()
    with patch("app.routers.ao_prospects.get_current_user", return_value=dict(USER)):
        d = cli.get("/api/ao/prospects").json()
        assert [s["code"] for s in d["statuts"]][:2] == ["a_contacter", "contacte"] and d["types_echange"]
        pid = d["prospects"][0]["id"]
        # Étape inconnue refusée, étape du référentiel acceptée.
        assert cli.patch(f"/api/ao/prospects/{pid}/statut", json={"statut": "en_discussion"}).status_code == 400
        assert cli.patch(f"/api/ao/prospects/{pid}/statut", json={"statut": "echantillon"}).json()["statut"] == "echantillon"
        # Journal : un appel daté, une relance posée.
        r = cli.post(f"/api/ao/prospects/{pid}/echanges", json={"type": "appel", "date": "2026-11-20", "contenu": "Rappel prévu",
                                                                "relance_le": "2026-12-15"}).json()
        assert r["prospect"]["nb_echanges"] == 1 and r["prospect"]["relance_le"] == "2026-12-15"
        assert r["echanges"][0]["type"] == "appel"
        assert cli.post(f"/api/ao/prospects/{pid}/echanges", json={"type": "fax"}).status_code == 400
        assert cli.post(f"/api/ao/prospects/{pid}/echanges", json={"type": "note"}).status_code == 400
        assert cli.patch(f"/api/ao/prospects/{pid}/relance", json={"relance_le": "15/12"}).status_code == 400
        assert cli.patch(f"/api/ao/prospects/{pid}/relance", json={"relance_le": ""}).json()["relance_le"] is None
        eid = r["echanges"][0]["id"]
        assert cli.delete(f"/api/ao/prospects/echanges/{eid}").json()["prospect"]["nb_echanges"] == 0
        # Favori propre à l'utilisateur.
        assert cli.post(f"/api/ao/prospects/{pid}/favori", json={"favori": True}).json()["favori"] == 1
    with patch("app.routers.ao_prospects.get_current_user", return_value={**USER, "id": 2}):
        assert next(p for p in cli.get("/api/ao/prospects").json()["prospects"] if p["id"] == pid)["favori"] == 0
    with patch("app.routers.ao_prospects.get_current_user", return_value=dict(USER)):
        # Étapes : une étape à rôle ne se supprime ni ne se désactive ; une étape libre, oui.
        st = {s["code"]: s for s in cli.get("/api/ao/prospects").json()["statuts"]}
        assert cli.delete(f"/api/ao/prospects/statuts/{st['converti']['id']}").status_code == 409
        assert cli.put(f"/api/ao/prospects/statuts/{st['contacte']['id']}", json={"libelle": "Contacté", "actif": False}).status_code == 409
        l = cli.post("/api/ao/prospects/statuts", json={"libelle": "Audit sur site", "ordre": 45}).json()
        audit = next(s for s in l if s["libelle"] == "Audit sur site")
        assert audit["code"] == "audit_sur_site" and audit["role"] is None
        assert cli.delete(f"/api/ao/prospects/statuts/{audit['id']}").status_code == 200


def test_doublons_et_fusion():
    from app.services import prospects_doublons as pdb
    existants = [
        {"id": 1, "nom": "Soontomax Taishan", "ville": "Taishan", "pays": "Chine", "site_web": "https://www.soontomax.com"},
        {"id": 2, "nom": "Shenzhen Johnson", "ville": "Shenzhen", "pays": "Chine", "site_web": "https://szjohnson.com"},
        {"id": 3, "nom": "Valco Melton France", "ville": "Lyon", "pays": "France", "groupe": "Graco"},
    ]
    c = pdb.doublons({"nom": "SOONTOMAX Paper Co., Ltd.", "site_web": "soontomax.com", "pays": "Chine", "ville": "Shanghai"}, existants)
    assert c[0]["id"] == 1 and "même site web" in c[0]["raisons"] and c[0]["homonyme"] is True
    assert not pdb.doublons({"nom": "Lecta", "site_web": "lecta.com"}, existants)
    g = pdb.doublons({"nom": "Valco Melton Spain", "groupe": "graco", "pays": "Espagne"}, existants)
    assert g and g[0]["id"] == 3 and "même groupe" in g[0]["raisons"]
    assert pdb.doublons({"nom": "Soontomax"}, existants, exclure=1) == []
    # Fusion : rien de saisi n'est écrasé, les listes s'unissent, la confiance ne baisse pas.
    base = {"nom": "A", "activite": "Saisi à la main", "catalogue": ["Papier"], "confiance": "haute",
            "contacts": {"emails": ["a@x.example"], "personnes": [{"nom": "Li"}]}, "sources": []}
    prop = {"nom": "A", "activite": "Proposé", "ville": "Ningbo", "catalogue": ["papier", "Film PP"], "confiance": "basse",
            "certifications": ["FSC"], "contacts": {"emails": ["b@x.example"], "personnes": [{"nom": "LI"}, {"nom": "Wu"}]},
            "sources": [{"url": "https://x.example"}]}
    f, champs = pdb.fusionner(base, prop)
    assert f["activite"] == "Saisi à la main" and f["ville"] == "Ningbo" and f["confiance"] == "haute"
    assert f["catalogue"] == ["Papier", "Film PP"] and f["certifications"] == ["FSC"]
    assert f["contacts"]["emails"] == ["a@x.example", "b@x.example"] and [x["nom"] for x in f["contacts"]["personnes"]] == ["Li", "Wu"]
    assert set(champs) >= {"ville", "catalogue", "certifications", "contacts", "sources"} and "activite" not in champs
    assert pdb.incomplete({"catalogue": [], "contacts": {}, "certifications": ["FSC"], "sources": [{"url": "u"}]}) == ["catalogue", "contacts"]


def _attendre(cond, s=8.0):
    import time
    fin = time.time() + s
    while time.time() < fin:
        if cond():
            return True
        time.sleep(0.1)
    return False


def test_api_import_et_complement():
    cli = _client()
    fiche = pia.normaliser_fiche({"nom": "X", "catalogue": ["Papier thermique"], "emails": ["ventes@x.example"],
                                  "certifications": ["FSC"], "sources": [{"url": "https://x.example"}]}, ["papier"])
    with patch("app.routers.ao_prospects.get_current_user", return_value=dict(USER)):
        # Import : le type se lit aux premiers octets, pas à l'extension.
        r = cli.post("/api/ao/prospects/import", files={"fichier": ("plaquette.png", b"<html>", "image/png")})
        assert r.status_code == 415
        with patch.object(pia, "lire_document", return_value={**fiche, "nom": "Plaquette SA"}):
            r = cli.post("/api/ao/prospects/import", files={"fichier": ("carte.pdf", b"%PDF-1.4 essai", "application/pdf")})
            assert r.status_code == 200, r.text
            bid = r.json()["id"]
            assert _attendre(lambda: cli.get(f"/api/ao/prospects/brouillons/{bid}").json()["statut"] == "pret")
        b = cli.get(f"/api/ao/prospects/brouillons/{bid}").json()
        assert b["type"] == "import" and b["fiche"]["nom"] == "Plaquette SA" and b["requete"] == "Plaquette SA"

        # Complément en masse : chaque fiche complétée arrive en brouillon, fusionnée.
        cibles = [p for p in cli.get("/api/ao/prospects").json()["prospects"] if p["nom"] in ("Lecta", "Sinosea")]
        with patch.object(pia, "rechercher_societe", return_value=fiche):
            lot = cli.post("/api/ao/prospects/enrichir", json={"ids": [p["id"] for p in cibles]}).json()
            assert lot["total"] == 2
            assert _attendre(lambda: cli.get(f"/api/ao/prospects/lots/{lot['id']}").json()["statut"] == "termine")
        l = cli.get(f"/api/ao/prospects/lots/{lot['id']}").json()
        assert l["faits"] == 2 and l["erreurs"] == 0 and l["prets"] == 2
        prets = [x for x in cli.get("/api/ao/prospects").json()["brouillons"] if x["lot_id"] == lot["id"]]
        b = cli.get(f"/api/ao/prospects/brouillons/{prets[0]['id']}").json()
        cible = next(p for p in cibles if p["id"] == b["prospect_id"])
        assert b["fiche"]["nom"] == cible["nom"]            # le nom saisi reste
        assert "catalogue" in b["champs"] and "Papier thermique" in b["fiche"]["catalogue"]
        # Une fiche déjà en attente de validation ne repart pas.
        assert cli.post("/api/ao/prospects/enrichir", json={"ids": [cible["id"]]}).status_code == 400

        # Fusion d'une fiche proposée dans une fiche existante.
        r = cli.post(f"/api/ao/prospects/{cible['id']}/fusionner", json={"fiche": b["fiche"], "brouillon_id": b["id"]}).json()
        assert "Papier thermique" in r["prospect"]["catalogue"]
        assert cli.get(f"/api/ao/prospects/brouillons/{b['id']}").json()["statut"] == "valide"

        # Doublons à la création.
        d = cli.post("/api/ao/prospects/doublons", json={"fiche": {"nom": "Lecta S.A.", "pays": "Espagne"}}).json()
        assert d and d[0]["nom"] == "Lecta"


def test_interpretation_locale():
    from app.services import prospects_decision as pdec
    ref = {"domaines": [{"code": "complexe_adhesif", "libelle": "Complexe adhésif"}, {"code": "papier", "libelle": "Papier"}],
           "pays": ["Chine", "Inde", "Turquie"], "confiances": [{"code": "haute", "libelle": "Confiance haute"}], "statuts": []}
    f = pdec.interpreter_local("complexeurs thermiques en Inde certifiés FSC", ref)
    assert f["domaines"] == ["complexe_adhesif"] and f["pays"] == ["Inde"]
    assert "thermiques" in f["mots"] and "fsc" in f["mots"] and not any(m.startswith("complex") for m in f["mots"])
    with patch.object(pia, "_client", return_value=None):
        assert pdec.interpreter("papier en Chine", ref)["source"] == "local"


class _FauxOutil:
    """Client qui rend directement l'entrée d'un outil."""

    def __init__(self, nom, entree):
        self.nom, self.entree, self.appels = nom, entree, []
        self.messages = self

    def create(self, **kw):
        self.appels.append(kw)
        usage = SimpleNamespace(input_tokens=1, output_tokens=1, cache_read_input_tokens=0, cache_creation_input_tokens=0)
        return SimpleNamespace(stop_reason="tool_use", model="m", usage=usage,
                               content=[_bloc(type="tool_use", name=self.nom, id="t", input=self.entree)])


def test_score_et_comparaison_service():
    from app.services import prospects_decision as pdec
    faux = _FauxOutil("rendre_scores", {"scores": [{"id": 1, "score": 140, "justification": "Fournit du papier thermique."},
                                                   {"id": 99, "score": 50, "justification": "intrus"}]})
    with patch.object(pdec, "_client", return_value=faux):
        r = pdec.scorer([{"id": 1, "nom": "A"}], "- Matières « frontal » (3) : Thermique eco")
    assert r == [{"id": 1, "score": 100, "justification": "Fournit du papier thermique."}]
    assert "Thermique eco" in faux.appels[0]["system"]
    ref = {"domaines": [{"code": "papier", "libelle": "Papier"}], "pays": ["Inde"], "confiances": [], "statuts": []}
    faux = _FauxOutil("appliquer_filtres", {"domaines": ["papier", "inconnu"], "pays": ["Inde", "Mars"], "confiance": [], "statut": [],
                                            "mots": ["thermique"], "societe": ""})
    with patch.object(pdec, "_client", return_value=faux):
        f = pdec.interpreter("papier thermique en Inde", ref)
    assert f["domaines"] == ["papier"] and f["pays"] == ["Inde"] and f["source"] == "ia"


def test_api_decision():
    from app.services import prospects_decision as pdec
    cli = _client()
    with patch("app.routers.ao_prospects.get_current_user", return_value=dict(USER)):
        d = cli.get("/api/ao/prospects").json()
        assert d["objectifs_email"][0]["code"] == "presentation"
        ini = next(p for p in d["prospects"] if p["statut"] == "a_contacter")
        # Email ouvert dans la messagerie : consigné, et le prospect passe à « contacté ».
        r = cli.post(f"/api/ao/prospects/{ini['id']}/email/envoye", json={"objet": "Samples", "objectif": "echantillon"}).json()
        assert r["statut"] == "contacte" and r["nb_echanges"] >= 1 and r["contacte_le"]
        j = cli.get(f"/api/ao/prospects/{ini['id']}/echanges").json()
        assert j[0]["type"] == "email" and "Demande d'échantillon" in j[0]["contenu"]
        # Interprétation (repli local sans clé).
        with patch.object(pia, "_client", return_value=None):
            f = cli.post("/api/ao/prospects/interpreter", json={"texte": "papier en Espagne"}).json()
            assert f["domaines"] == ["papier"] and f["pays"] == ["Espagne"]
            assert cli.post("/api/ao/prospects/scorer", json={}).status_code == 503
        # Découverte : liste en brouillon, sociétés déjà en base repérées.
        with patch.object(pdec, "decouvrir", return_value=[{"nom": "Lecta", "pays": "Espagne", "ville": "Barcelone", "site_web": "https://www.lecta.com", "resume": "Papetier"},
                                                           {"nom": "Nouveau SA", "pays": "Italie", "ville": "", "site_web": "", "resume": "Film"}]):
            bid = cli.post("/api/ao/prospects/decouvrir", json={"texte": "papier couché Espagne"}).json()["id"]
            assert _attendre(lambda: cli.get(f"/api/ao/prospects/brouillons/{bid}").json()["statut"] == "pret")
        socs = cli.get(f"/api/ao/prospects/brouillons/{bid}").json()["fiche"]["societes"]
        assert socs[0]["deja"] and socs[1]["deja"] is None
        # Scores en tâche de fond.
        ids = [p["id"] for p in d["prospects"][:3]]
        with patch.object(pia, "_client", return_value=object()), \
                patch.object(pdec, "scorer", side_effect=lambda ps, prof: [{"id": p["id"], "score": 70, "justification": "ok"} for p in ps]):
            lot = cli.post("/api/ao/prospects/scorer", json={"ids": ids}).json()
            assert lot["type"] == "score" and lot["total"] == 3
            assert _attendre(lambda: cli.get(f"/api/ao/prospects/lots/{lot['id']}").json()["statut"] == "termine")
        assert cli.get(f"/api/ao/prospects/{ids[0]}").json()["score"] == 70
        # Comparaison.
        assert cli.post("/api/ao/prospects/comparer", json={"ids": ids[:1]}).status_code == 400
        with patch.object(pdec, "comparer", return_value="Retenir A."):
            assert cli.post("/api/ao/prospects/comparer", json={"ids": ids[:2], "question": "papier ?"}).json()["synthese"] == "Retenir A."
        with database.get_db() as conn:
            from app.services import prospects_decision as pd2
            assert isinstance(pd2.profil_achats(conn), str)


def test_api_groupe():
    cli = _client()
    with patch("app.routers.ao_prospects.get_current_user", return_value=dict(USER)):
        ids = [p["id"] for p in cli.get("/api/ao/prospects").json()["prospects"][:4]]
        l = cli.post("/api/ao/prospects/groupe/statut", json={"ids": ids, "statut": "devis"}).json()
        assert len(l) == 4 and {p["statut"] for p in l} == {"devis"}
        # « Fournisseur » ne se pose pas en groupe : il crée l'entrée du carnet.
        assert cli.post("/api/ao/prospects/groupe/statut", json={"ids": ids, "statut": "converti"}).status_code == 400
        assert cli.post("/api/ao/prospects/groupe/statut", json={"ids": [], "statut": "devis"}).status_code == 400
        assert cli.post("/api/ao/prospects/groupe/statut", json={"ids": ids, "statut": "inconnu"}).status_code == 400


def test_garde_fous_reseau():
    from app.services import prospects_icones as ic
    assert ic.hote_du_site("https://www.Exemple.com/a") == "www.exemple.com"
    assert ic.hote_du_site("exemple.com") == "exemple.com"
    assert ic.hote_du_site("ftp://exemple.com") is None
    assert ic.hote_du_site("http://exemple.com:8000") is None
    assert ic.hote_du_site("http://localhost") is None
    # Une adresse interne n'est jamais appelée par le serveur.
    assert ic.hote_public("127.0.0.1") is False
    assert ic.hote_public("10.0.0.8") is False


def _png(cote=96):
    import io
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGBA", (cote * 3, cote), (20, 120, 200, 255)).save(b, "PNG")
    return b.getvalue()


def test_logo_candidats_et_controles():
    from app.services import prospects_logos as pl
    html = ('<html><head><link rel="icon" href="/fav.png"><link rel="apple-touch-icon" href="/touch.png">'
            '<meta property="og:image" content="https://cdn.ex.com/usine.jpg"><meta property="og:image" content="/img/logo-og.png">'
            '</head><body><header><img class="brand" src="/a.png"><img id="site-logo" src="/Style Library/logo.svg"></header></body></html>')
    c = pl.candidats(html, "https://www.ex.com/fr/")
    # Le logo de l'en-tête d'abord ; une photo og:image sans « logo » est écartée.
    assert c[:4] == ["https://www.ex.com/Style%20Library/logo.svg", "https://www.ex.com/touch.png",
                     "https://www.ex.com/img/logo-og.png", "https://www.ex.com/fav.png"]
    assert "https://cdn.ex.com/usine.jpg" not in c and c[-1] == "https://www.ex.com/favicon.ico"
    # PNG décodé, réduit à 256 px, réenregistré ; un faux PNG refusé.
    r = pl.normaliser(_png(200))
    assert r[1] == "png" and pl.taille_ok(*r)
    from PIL import Image
    import io
    assert max(Image.open(io.BytesIO(r[0])).size) <= 256
    assert pl.normaliser(b"\x89PNG\r\n\x1a\n tronque") is None
    assert pl.normaliser(b"<html>") is None
    # SVG nettoyé : ni script, ni on*, ni lien externe ; DOCTYPE refusé.
    piege = (b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"><script>alert(2)</script>'
             b'<a href="javascript:x"><rect style="fill:url(http://x)" width="1" height="1"/></a><image href="http://e/x.png"/>'
             b'<rect fill="url(#g)" width="2" height="2"/></svg>')
    propre = pl.normaliser(piege)
    assert propre[1] == "svg"
    t = propre[0].decode()
    assert "script" not in t and "onload" not in t and "javascript" not in t and "http://e" not in t and "http://x" not in t
    assert 'url(#g)' in t
    assert pl.nettoyer_svg(b'<!DOCTYPE svg [<!ENTITY x "y">]><svg xmlns="http://www.w3.org/2000/svg"/>') is None


def test_api_logos():
    import tempfile
    from app.services import prospects_logos as pl
    cli = _client()
    # Les logos du test vont dans un dossier jetable, jamais dans data/uploads du dépôt.
    with tempfile.TemporaryDirectory() as tmp, patch.object(pl, "DOSSIER", tmp), \
            patch("app.routers.ao_prospects.get_current_user", return_value=dict(USER)):
        d = cli.get("/api/ao/prospects").json()
        pid = d["prospects"][0]["id"]
        assert cli.get(f"/api/ao/prospects/{pid}/logo").status_code == 404
        # Envoi manuel : contrôlé, servi par MySifa, jamais remplacé automatiquement.
        assert cli.post(f"/api/ao/prospects/{pid}/logo", files={"fichier": ("x.png", b"<html>", "image/png")}).status_code == 415
        p = cli.post(f"/api/ao/prospects/{pid}/logo", files={"fichier": ("logo.png", _png(), "image/png")}).json()
        assert p["logo_source"] == "manuel" and p["logo_fichier"] == f"{pid}.png"
        r = cli.get(f"/api/ao/prospects/{pid}/logo")
        assert r.status_code == 200 and r.headers["content-type"] == "image/png" and "sandbox" in r.headers["content-security-policy"]
        # Retrait : l'initiale revient, plus de recherche automatique.
        p = cli.delete(f"/api/ao/prospects/{pid}/logo").json()
        assert p["logo_fichier"] is None and p["logo_source"] == "retire"
        assert cli.get(f"/api/ao/prospects/{pid}/logo").status_code == 404
        # Rattrapage en tâche de fond : fiches avec site, jamais cherchées.
        trouves = {"n": 0}

        def faux(site, delai_total=15.0):
            trouves["n"] += 1
            return (_png(), "png") if "lecta" in site else None
        with patch.object(pl, "recuperer", side_effect=faux):
            lot = cli.post("/api/ao/prospects/logos", json={}).json()
            assert lot["type"] == "logos" and lot["total"] >= 20
            assert _attendre(lambda: cli.get(f"/api/ao/prospects/lots/{lot['id']}").json()["statut"] == "termine", 15)
        liste = {x["nom"]: x for x in cli.get("/api/ao/prospects").json()["prospects"]}
        assert liste["Lecta"]["logo_source"] == "auto" and liste["Lecta"]["logo_fichier"]
        assert liste["Ultra"]["logo_source"] == "absent"
        assert next(x for x in liste.values() if x["id"] == pid)["logo_source"] == "retire"
        # Création d'une fiche : le logo est cherché en fond, sans bloquer l'enregistrement.
        with patch.object(pl, "recuperer", return_value=(_png(), "png")):
            n = cli.post("/api/ao/prospects", json={"nom": "Logo Neuf", "pays": "Italie", "site_web": "https://neuf.example"}).json()
            assert _attendre(lambda: cli.get(f"/api/ao/prospects/{n['id']}").json()["logo_fichier"] is not None)
        with patch.object(pl, "recuperer", return_value=None):
            assert cli.post(f"/api/ao/prospects/{n['id']}/logo/recuperer").status_code == 404


def test_roles():
    cli = _client()
    with patch("app.routers.ao_prospects.get_current_user", return_value={**USER, "role": "fabrication"}):
        assert cli.get("/api/ao/prospects").status_code == 403


if __name__ == "__main__":
    for nom, fn in list(globals().items()):
        if nom.startswith("test_") and callable(fn):
            fn()
            print(f"ok  {nom}")
