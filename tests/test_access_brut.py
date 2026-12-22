"""Copie intégrale d'Access (22/12/2026), de bout en bout.

Les vrais scripts du poste Windows lisent une fausse base Access et parlent aux
vraies fonctions du pont, sur une base neuve. Vérifie que rien ne se perd, que
les saisies MySifa tiennent, et qu'une case d'outil douteuse reste vide.

Lancer : python3 tests/test_access_brut.py
"""
import contextlib
import datetime as dt
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
import types

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
TMP = tempfile.mkdtemp()
os.environ["DB_PATH"] = os.path.join(TMP, "essai.db")
os.environ["MIGRATIONS_DISABLED"] = "0"
os.environ["MYSIFA_API_KEY"] = "essai"

with contextlib.redirect_stdout(io.StringIO()):
    import database  # noqa: E402,F401
from database import get_db  # noqa: E402
from app.routers import api_bridge as pont  # noqa: E402
from app.services import access_brut  # noqa: E402
from app.services.of_depuis_fiche import completer_of  # noqa: E402
from app.services.of_proposition import proposer  # noqa: E402

pont._require_scope = lambda *a, **k: None


def verifier(nom, obtenu, attendu):
    assert obtenu == attendu, "%s : %r au lieu de %r" % (nom, obtenu, attendu)
    print("  OK  " + nom)


# ── Fausse base Access ───────────────────────────────────────────────────
rapport = open(os.path.join(RACINE, "scripts", "rapport_access_fichestechniques.txt"),
               encoding="utf-8-sig").read()
COLS_FICHE = re.findall(r"^\s+\d+\s+(\S+)\s{2,}", rapport, re.M)
assert len(COLS_FICHE) == 120, len(COLS_FICHE)
fiche = dict.fromkeys(COLS_FICHE)
fiche.update(reference="931/0002 - COHESIO2", modif=dt.datetime(2026, 12, 1), date_creation="13/04/2026",
             machine="COHESIO 2", outil="Plaque", outilnumerosifa="1986-P", outilmagnetique="201-P",
             nbdents="201", nbetiquette="3 500", diametreext="Maxi 200 mm", poids="12,5",
             choix_tolerance="+/- 5 %", choix_bobinettes_completes="Oui", nb_etiquette_numerique=3500,
             impression_divers="Repère noir", reglage_barre="4", pant4="485 C", matprotect="PE",
             fichier=b"\x00image", problemes="Casse en rive", eticoins="Ronds")
OF_L = {"id_of": 1, "numero_of": "9939999", "date_creation": dt.datetime(2026, 12, 2), "date_delai": None,
        "format": "931/0002 - COHESIO2", "numero_plaque": "12", "observations": "Palettes filmées",
        "terminé": False, "galets_pression": True}


def outil_reel(code, **autres):
    """Une ligne d'outil_COHESIO, avec les vrais noms de colonnes d'Access."""
    d = {"Code outil": code, "Libellé outil": "Plaque", "Forme": "Rect", "Type ": "Synthétique", "hauteur": 445.0,
         "Nb_Dents": 201.0, "ID Fourn": "Wink", "Angles coupe": "70°", "N° Magnétique": "201-P",
         "N de tour": 168903.5, "Pression-1": 500.0, "vitesse-1": 130.0, "CP": "CP0", "autre 1": "1986-P",
         "hauteur théorique": 444.0, "CP théorique": "CP+1"}
    d.update(autres)
    return d


BASES = {
    "of.mdb": {
        # « 20 » vient après 600 lignes qui contiennent toutes ces deux chiffres
        # (201 dents) : il doit être trouvé quand même.
        "outil_COHESIO": [outil_reel("5%03d" % i) for i in range(600)] + [
            outil_reel("1874", **{"Pression-1": 0.0}),
            outil_reel("2223", **{"Pression-1": 0.0}), outil_reel("2223"),
            outil_reel("20")],
        "t_of": [OF_L], "MSysObjects": [{"a": 1}], "mat_mat": [{"CODE1": 1}],
        "Mots de passe": [{"a": 1}],
        "t_outils": [
            {"Numéro outil": "1986-P", "Forme": "Rect", "Angle": "60°", "CP": "CP-6", "Hauteur": 445,
             "Vitesse": 90, "Press déc": 520, "Nb tours": 31612.01864692287, "Fournisseur": "Maxcess", "mdp": "x"},
            {"Numéro outil": "1986", "Forme": "Rond", "Angle": "90°"},
            # Deux lignes pour le même outil, vitesses contradictoires.
            {"Numéro outil": "77", "Forme": "Rect", "Angle": "75°", "Vitesse": 80},
            {"Numéro outil": "77", "Forme": "Rect", "Angle": "75°", "Vitesse": 120},
        ] + [{"Numéro outil": "X%d" % i, "Angle": "60°", "CP": "1"} for i in range(450)],
    },
    # Access garde des fiches depuis 2001 : elles ne doivent pas partir.
    "sifa_fiches_techniques.mdb": {"fiches_techniques": [
        fiche, dict(fiche, reference="1/2012", modif=dt.datetime(2024, 12, 31)),
        dict(fiche, reference="1/sans date", modif=None)], "machines": [{"nom": "COHESIO 2"}]},
}


class Row(tuple):
    def __new__(cls, vals, desc):
        r = tuple.__new__(cls, vals)
        r.cursor_description = desc
        return r

    def __getattr__(self, nom):
        for d, v in zip(self.__dict__["cursor_description"], self):
            if d[0] == nom:
                return v
        raise AttributeError(nom)


class Cur:
    def __init__(self, tables):
        self.t = tables

    def tables(self):
        self.rows = [(None, None, n, "SYNONYM" if n == "mat_mat" else "TABLE") for n in self.t]
        return self

    def execute(self, sql, params=()):
        if "LEFT JOIN t_fiches_techniques" in sql:
            alias = re.findall(r"AS (\w+)\s*(?:,|\n\s+FROM)", sql)
            source = dict(re.findall(r"t_of\.\[?(\w+)\]?\s+AS (\w+)", sql))
            inverse = {v: k for k, v in source.items()}
            self.description = [(a, str) for a in alias]
            self.rows = [Row([l.get(inverse.get(a)) for a in alias], self.description) for l in self.t["t_of"]]
            return self
        table = re.search(r"FROM\s+\[([^\]]+)\]", sql).group(1)
        lignes = self.t[table]
        noms = list(lignes[0])
        if "SELECT *" not in sql:
            demandes = re.findall(r"\[([^\]]+)\]", sql.split("FROM")[0])
            assert set(demandes) <= set(noms), demandes
            noms = demandes
        self.description = [(n, bytes if isinstance(lignes[0].get(n), bytes) else str) for n in noms]
        self.rows = [] if "1=0" in sql else [Row([l.get(n) for n in noms], self.description) for l in lignes]
        return self

    def fetchall(self):
        return self.rows

    def fetchmany(self, n):
        return self.rows[:n]


class Conn:
    def __init__(self, chaine):
        self.t = BASES[re.split(r"[\\/]", chaine.rstrip(";"))[-1]]

    def cursor(self):
        return Cur(self.t)

    def close(self):
        pass


ENVOIS = []
ROUTES = {"/of": (pont.push_of, pont.OFPushIn), "/access-table": (pont.push_access_table, pont.AccessTableIn),
          "/fiche-technique": (pont.push_fiche_technique, pont.FicheTechniqueIn),
          "/passage": (pont.enregistrer_passage, pont.PassageIn)}


def post(url, json=None, **_):
    chemin = url.split("/api/bridge")[1]
    ENVOIS.append((chemin, json))
    f, modele = ROUTES[chemin]
    corps = __import__("json").loads(__import__("json").dumps(json))   # comme sur le réseau
    r = f(modele(**corps), x_api_key="essai")
    return types.SimpleNamespace(raise_for_status=lambda: None, json=lambda: r)


sys.modules["pyodbc"] = types.SimpleNamespace(connect=Conn)
sys.modules["requests"] = types.SimpleNamespace(post=post, HTTPError=type("HTTPError", (Exception,), {}))


def script(nom, **remplace):
    spec = importlib.util.spec_from_file_location(nom, os.path.join(RACINE, "scripts", nom + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    for k, v in remplace.items():
        setattr(m, k, v)
    return m


def lancer(m):
    sys.argv = ["script"]
    sortie = io.StringIO()
    with contextlib.redirect_stdout(sortie):
        m.main()
    assert "[ERREUR]" not in sortie.getvalue(), sortie.getvalue()
    return sortie.getvalue()


for nom in ("access_sync_fiches", "access_sync_of"):
    # Sortie redirigée vers un fichier sous Windows : cp1252, qui n'a pas « → ».
    console, sys.stdout = sys.stdout, io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    os.environ["MYSIFA_API_KEY_PONT"] = "cle_pont"
    try:
        cle, codage = script(nom).HEADERS["X-Api-Key"], sys.stdout.encoding
    finally:
        sys.stdout = console
        del os.environ["MYSIFA_API_KEY_PONT"]
    verifier(nom + " : clé du pont d'abord, sortie en UTF-8", (cle, codage), ("cle_pont", "utf-8"))
    verifier(nom + " : à défaut, MYSIFA_API_KEY", script(nom).HEADERS["X-Api-Key"], "essai")

s_fiches = script("access_sync_fiches", LAST_RUN_FILE=os.path.join(TMP, "l"), SYNC_STATE_FILE=os.path.join(TMP, "e"))
s_of = script("access_sync_of", TABLES_STATE_FILE=os.path.join(TMP, "t"))
lancer(s_fiches)
lancer(s_of)

with get_db() as conn:
    verifier("fiches d'avant 2025 ou sans date : pas envoyées", [r[0] for r in conn.execute(
        "SELECT reference FROM fiches_techniques")], ["931/0002 - COHESIO2"])
    ft = dict(conn.execute("SELECT * FROM fiches_techniques").fetchone())
    for col, val in (("dia_ext", "Maxi 200 mm"), ("poids", 12.5), ("nb_etiq_bobin", 3500), ("tolerance", "+/- 5 %"),
                     ("bobinettes_completes", "Oui"), ("nb_etiq_numerique", "3500"), ("impression_divers", "Repère noir"),
                     ("tete4_pantone", "485 C"), ("matiere_protect", "PE"), ("problemes", "Casse en rive"),
                     ("date_creation", "13/04/2026"), ("outil1_magnetique", "201-P")):
        verifier("fiche : " + col, ft[col], val)
    brut = access_brut.lire(conn, "fiches", "931/0002 - cohesio2")
    remplies = {k for k, v in fiche.items() if v is not None and k != "fichier"}
    verifier("fiche : toutes les cases remplies sont gardées", set(brut), remplies)
    verifier("fiche : réglage sans case, montré en lecture seule",
             [x for x in access_brut.autres_donnees_fiche(conn, ft["reference"]) if "barre" in x["libelle"]],
             [{"libelle": "Réglage barre", "valeur": "4"}])

    of = dict(conn.execute("SELECT * FROM of_imports").fetchone())
    verifier("OF : observations", of["observations"], "Palettes filmées")
    verifier("OF : n° de plaque gardé", access_brut.lire(conn, "of", "9939999")["numero_plaque"], "12")

    sources = {r[0] for r in conn.execute("SELECT DISTINCT source FROM access_brut WHERE source LIKE 'table:%'")}
    verifier("tables : ni système, ni RVGI, ni mots de passe", sources,
             {"table:of.mdb/outil_COHESIO", "table:of.mdb/t_outils", "table:sifa_fiches_techniques.mdb/machines"})
    verifier("tables : toutes les lignes, par lots", conn.execute(
        "SELECT COUNT(*) FROM access_brut WHERE source='table:of.mdb/t_outils'").fetchone()[0], 454)
    verifier("tables : aucun secret", conn.execute(
        "SELECT COUNT(*) FROM access_brut WHERE donnees LIKE '%mdp%'").fetchone()[0], 0)

    attendu = {"outil_1_forme": "Rect", "outil_1_numero": "1986-P", "outil_1_angle": "60°", "outil_1_mag": "201-P",
               "outil_1_cp": "CP-6", "outil_1_hauteur": 445.0, "outil_1_nb_tours": "31612,019",
               "outil_1_vitesse": "90", "outil_1_press_dec": "520", "outil_1_fournisseur": "Maxcess"}
    champs = proposer(conn, ft["id"], 201600)["champs"]
    verifier("création d'OF : la ligne d'outil d'Access", {k: champs.get(k) for k in attendu}, attendu)
    complet = completer_of(conn, of)
    verifier("aperçu d'OF : la même", {k: complet.get(k) for k in attendu}, attendu)
    verifier("deux lignes contradictoires : vitesse vide, angle gardé", access_brut.outil_access(conn, "77"),
             {"forme": "Rect", "angle": "75°"})
    verifier("outil inconnu : rien", access_brut.outil_access(conn, "198"), {})
    reel = {"forme": "Rect", "angle": "70°", "mag": "201-P", "cp": "CP0", "hauteur": "445",
            "nb_tours": "168903,5", "vitesse": "130", "fournisseur": "Wink"}
    verifier("vrais noms de colonnes, pression à 0 laissée vide", access_brut.outil_access(conn, "1874"), reel)
    verifier("pression 0 contre 500 : contradiction, vide", access_brut.outil_access(conn, "2223"), reel)
    verifier("numéro court noyé dans 600 lignes", access_brut.outil_access(conn, "20"), dict(reel, press_dec="500"))
    from app.services.fiche_pdf import generate_fiche_pdf
    from app.services.of_pdf_generator import generate_of_pdf
    import pdfplumber
    texte = pdfplumber.open(io.BytesIO(generate_fiche_pdf(ft))).pages[0].extract_text()
    for t in ("Maxi 200 mm", "+/- 5 %", "Repère noir", "485 C", "Casse en rive", "13/04/2026", "Ronds"):
        assert t in texte, (t, texte)
    texte = pdfplumber.open(io.BytesIO(generate_of_pdf(complet))).pages[0].extract_text()
    for t in ("31612,019", "Maxcess", "CP-6", "520", "+/- 5 %", "Palettes filmées"):
        assert t in texte, (t, texte)
    print("  OK  fiche et OF imprimés avec ces valeurs")
    from app.services.of_pdf_generator import _fmt, _fmt_tours
    verifier("nombres imprimés : virgule, 3 décimales aux tours",
             [_fmt_tours("31612,0186"), _fmt_tours("168903,5"), _fmt_tours("env. 3000"), _fmt_tours(None), _fmt(1.7999999523)],
             ["31612,019", "168903,5", "env. 3000", "", "1,8"])
    verifier("date de création à 0 dans Access : case vide",
             [access_brut.traduire({"date_creation": v}, {"date_creation": "date_creation"}) for v in ("0", "28/01/2025")],
             [{}, {"date_creation": "28/01/2025"}])

    from app.services.documents_verite import appliquer_maj
    appliquer_maj(conn, "fiches_techniques", ft["id"], {"tolerance": "+/- 10 %"}, origine="manuel", marquer_manuels=True)
    conn.commit()

# Deuxième passage : rien de neuf côté tables et fiches ; une ligne retirée
# d'Access disparaît ici, une saisie MySifa tient.
ENVOIS.clear()
lancer(s_fiches)
lancer(s_of)
verifier("passage sans changement : ni fiche ni table renvoyée",
         [c for c, _ in ENVOIS if c in ("/fiche-technique", "/access-table")], [])
BASES["of.mdb"]["t_outils"] = BASES["of.mdb"]["t_outils"][:4]
fiche["choix_tolerance"] = "+/- 7 %"
fiche["remarques"] = "Neuve"
lancer(s_fiches)
lancer(s_of)
with get_db() as conn:
    verifier("ligne retirée d'Access : retirée ici", conn.execute(
        "SELECT COUNT(*) FROM access_brut WHERE source='table:of.mdb/t_outils'").fetchone()[0], 4)
    r = conn.execute("SELECT tolerance, remarque FROM fiches_techniques").fetchone()
    verifier("saisie MySifa gardée, le reste suit Access", tuple(r), ("+/- 10 %", "Neuve"))
    # L'ancien script, tant qu'il n'est pas remplacé sur le poste.
    pont.push_fiche_technique(pont.FicheTechniqueIn(reference="1/0001", dia_ext=200), x_api_key="x")
    verifier("ancien script toujours accepté", conn.execute(
        "SELECT dia_ext FROM fiches_techniques WHERE reference='1/0001'").fetchone()[0], 200.0)
print("\nTous les cas passent.")
