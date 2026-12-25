# -*- coding: utf-8 -*-
"""Registre des blocs capturables en widget d'accueil.

Ce que ce test protège :

1. **Un widget ne casse pas en silence.** Chaque bloc du registre doit exister
   dans le code (un data-bloc qui le porte). Un bloc retiré d'une page sans
   alias laisserait les widgets des utilisateurs sur un bloc fantôme.
2. **Un nom de bloc n'est porté que par un seul fichier.** Deux pages qui
   déclarent le même nom : le widget ne saurait pas laquelle charger.
3. **Un data-bloc du code est déclaré au registre.** Sinon il est invisible à
   la capture — le plus souvent une faute de frappe.
4. **La validation serveur tient ses promesses** : 4 valeurs au maximum, URL
   interne uniquement, clés et alertes contrôlées.
5. **Une source lit un bloc qui existe** (static/mysifa_blocs_sources.js).
6. **Un bloc déplacé garde ses widgets** : l'URL suit l'emplacement actuel et
   conserve les filtres capturés.

Lancer : python3 tests/test_blocs_registre.py
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
os.chdir(RACINE)
sys.path.insert(0, str(RACINE))

# Module pur : aucun import de base ni de FastAPI.
import importlib.util

_spec = importlib.util.spec_from_file_location("blocs_registre", RACINE / "app/services/blocs_registre.py")
reg = importlib.util.module_from_spec(_spec)
sys.modules["blocs_registre"] = reg
_spec.loader.exec_module(reg)

# data-bloc="x" (HTML), 'data-bloc':'x' (h()/el()), "data-bloc": "x" — jamais
# data-bloc-valeur-… ni data-bloc-objet (le caractère suivant est un guillemet,
# un « = » ou un « : »).
MOTIF = re.compile(r"""['"]?data-bloc['"]?\s*[:=]\s*['"]([a-z0-9][a-z0-9.\-]*)['"]""")
# Le moteur et sa documentation citent des exemples de noms : hors périmètre.
EXCLUS = {"static/mysifa_blocs.js", "static/mysifa_accueil.js", "static/mysifa_blocs_sources.js",
          "static/mysifa_blocs_filtres.js"}

echecs = []


def verifier(cond, msg):
    if not cond:
        echecs.append(msg)


def _fichiers():
    for f in list(Path("app/web").rglob("*.py")) + list(Path("static").rglob("*.js")):
        rel = f.as_posix()
        if rel in EXCLUS or "/__pycache__/" in rel:
            continue
        try:
            yield rel, f.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue


TEXTES = dict(_fichiers())


def noms_dans_le_code() -> dict[str, set[str]]:
    """Noms posés directement en data-bloc (le cas courant)."""
    trouves: dict[str, set[str]] = {}
    for rel, texte in TEXTES.items():
        for m in MOTIF.finditer(texte):
            trouves.setdefault(m.group(1), set()).add(rel)
    return trouves


def fichiers_citant(nom: str) -> set[str]:
    """Fichiers où le nom apparaît en chaîne littérale. Un bloc peut recevoir
    son nom selon le cas (`bloc = cle === 'a' ? 'x.y.a' : 'x.y.b'`) : le
    registre est alors cité sans être collé à « data-bloc »."""
    motif = re.compile(r"""['"]""" + re.escape(nom) + r"""['"]""")
    return {rel for rel, texte in TEXTES.items() if motif.search(texte)}


# ── 1-3. Registre ↔ code ────────────────────────────────────────────────
for e in reg.erreurs_registre():
    verifier(False, "registre : " + e)

code = noms_dans_le_code()
_LUS = Path("static/mysifa_blocs_sources.js").read_text(encoding="utf-8")
for nom, bloc in reg.BLOCS.items():
    cites = fichiers_citant(nom)
    if bloc.retire:
        verifier(not cites, f"{nom} : marqué retire=True mais encore cité dans {sorted(cites)}")
        verifier(f'"{nom}": function' in _LUS, f"{nom} : retiré de sa page sans source — ses indicateurs seraient vides")
        continue
    verifier(cites, f"{nom} : déclaré au registre mais absent du code "
                    "(bloc retiré ? poser son nom en alias du bloc qui le remplace)")
    verifier(len(cites) <= 1, f"{nom} : porté par plusieurs fichiers {sorted(cites)}")
for nom, fichiers in code.items():
    verifier(reg.resoudre(nom) is not None,
             f"{nom} : data-bloc présent dans {sorted(fichiers)} mais absent du registre")
    verifier(nom not in reg._index_alias(),
             f"{nom} : le code utilise un ancien nom (alias) — utiliser le nom actuel")

# ── 3bis. Sources : chaque source lit un bloc déclaré ───────────────────
SOURCES = Path("static/mysifa_blocs_sources.js").read_text(encoding="utf-8")
for nom in re.findall(r'^    "([a-z0-9.\-]+)": function', SOURCES, flags=re.M):
    verifier(nom in reg.BLOCS, f"source {nom} : aucun bloc de ce nom au registre")

# ── 3ter. Filtres décrits : chaque description vise un bloc déclaré ─────
FILTRES_JS = Path("static/mysifa_blocs_filtres.js").read_text(encoding="utf-8")
for nom in re.findall(r'^    "([a-z0-9.\-]+)": (?:PROD|\[)', FILTRES_JS, flags=re.M):
    verifier(nom in reg.BLOCS, f"filtres {nom} : aucun bloc de ce nom au registre")

# ── 3quater. Badges colorés : la page et la source fournissent le ton ───
TONS_CONFIG = re.search(r"^TONS_ETAT = \(([^)]*)\)", Path("config.py").read_text(encoding="utf-8"), flags=re.M)
verifier(TONS_CONFIG and tuple(re.findall(r'"([a-z]+)"', TONS_CONFIG.group(1))) == reg.TONS,
         "TONS du registre et TONS_ETAT de config.py divergent")
_sources_par_nom = dict(re.findall(r'^    "([a-z0-9.\-]+)": function(.*?)(?=^    "[a-z0-9.\-]+": function|\Z)',
                                   SOURCES.split("var SERIES = {", 1)[0], flags=re.M | re.S))
for nom, b in reg.BLOCS.items():
    for cle in b.tons:
        verifier(any(f"data-bloc-ton-{cle}" in TEXTES[f] for f in fichiers_citant(nom)),
                 f"{nom} : ton {cle!r} déclaré mais la page ne pose pas data-bloc-ton-{cle}")
        corps = _sources_par_nom.get(nom)
        if corps is not None:
            verifier(re.search(r"\{\s*" + re.escape(cle) + r"\s*:[^{}]*\}\s*\)", corps),
                     f"source {nom} : ton {cle!r} non rendu (troisième argument de r())")

# ── 3quater-bis. Grand format : la série ou la liste existe ─────────────
_noms_de = lambda objet: set(re.findall(r'^    "([a-z0-9.\-]+)": function', SOURCES.split("var " + objet + " = {", 1)[1].split("\n  };", 1)[0], flags=re.M)) \
    if ("var " + objet + " = {") in SOURCES else set()
SERIES_JS, LISTES_JS, JOURNEES_JS = _noms_de("SERIES"), _noms_de("LISTES"), _noms_de("JOURNEES")
for nom, b in reg.BLOCS.items():
    if b.series:
        verifier(nom in SERIES_JS, f"{nom} : series= déclaré mais aucune entrée dans SERIES (mysifa_blocs_sources.js)")
    if b.liste:
        verifier(nom in LISTES_JS, f"{nom} : liste=True mais aucune entrée dans LISTES (mysifa_blocs_sources.js)")
    if b.journee:
        verifier(nom in JOURNEES_JS, f"{nom} : journee=True mais aucune entrée dans JOURNEES (mysifa_blocs_sources.js)")
    verifier(not b.tableau or b.liste, f"{nom} : tableau=True exige liste=True (ses lignes viennent de LISTES)")
for nom in SERIES_JS | LISTES_JS | JOURNEES_JS:
    verifier(nom in reg.BLOCS and reg.BLOCS[nom].grand, f"{nom} : série ou liste sans déclaration au registre")
try:
    reg.valider_widget({"bloc": "messages.non-lus", "hauteur": "l"}, creation=False)
    verifier(False, "grand format accepté sur un bloc sans série ni liste")
except ValueError:
    pass
verifier(reg.valider_widget({"bloc": "stock.dashboard.reappro", "hauteur": "l"}, creation=False)["hauteur"] == "l",
         "grand format accepté sur un bloc à liste")

# ── 3quinquies. Pastille d'appli : chaque icône est dessinée ────────────
ACCUEIL_JS = Path("static/mysifa_accueil.js").read_text(encoding="utf-8")
_icones = re.search(r"var ICONES_APPLI = \{(.*?)\n  \};", ACCUEIL_JS, flags=re.S)
for ic in reg.ICONES_APPLI:
    verifier(_icones and re.search(r"^\s*" + ic + r":", _icones.group(1), flags=re.M),
             f"icône d'appli {ic!r} absente d'ICONES_APPLI (mysifa_accueil.js)")

# ── 4. Validation ───────────────────────────────────────────────────────
NOM_TEST = "test.onglet.bloc"
reg.APPLIS["test"] = reg.Appli("Test", "accueil", "accent")
reg.BLOCS[NOM_TEST] = reg.Bloc(
    appli="test", libelle="Bloc de test", url="/test?tab=a#vue", type="liste",
    valeurs=(("lignes", "Lignes"), ("a", "A"), ("b", "B"), ("c", "C"), ("d", "D")),
    textes=("d",),
    alias=("test.ancien.bloc",),
)


def creer(**k):
    base = {"bloc": NOM_TEST, "url_capture": "/test?tab=a#vue", "nom": "Mon widget",
            "valeurs": [{"cle": "lignes"}], "affichage": "bloc", "hauteur": "m"}
    base.update(k)
    return reg.valider_widget(base, creation=True)


def refuse(msg, **k):
    try:
        creer(**k)
    except ValueError:
        return
    verifier(False, "devrait être refusé : " + msg)


ok = creer()
verifier(ok["bloc"] == NOM_TEST and ok["valeurs"] == [{"cle": "lignes", "alerte": None}], "création simple")
verifier(creer(bloc="test.ancien.bloc")["bloc"] == NOM_TEST, "un alias est résolu vers le nom actuel")

cinq = [{"cle": c} for c in ("lignes", "a", "b", "c", "d")]
refuse("5 valeurs", valeurs=cinq)
verifier(len(creer(valeurs=cinq[:4])["valeurs"]) == 4, "4 valeurs acceptées")
refuse("clé inconnue", valeurs=[{"cle": "inconnue"}])
refuse("clé en double", valeurs=[{"cle": "a"}, {"cle": "a"}])
refuse("bloc inconnu", bloc="nexiste.pas.du-tout")
refuse("url absolue", url_capture="https://exemple.com/stock")
refuse("url protocole relatif", url_capture="//exemple.com/stock")
refuse("url relative", url_capture="stock?tab=a")
verifier(reg.valider_widget({"url_capture": "/test?bloc_periode=last7"}, creation=False)
         == {"url_capture": "/test?bloc_periode=last7"}, "modification des filtres : adresse acceptée")
try:
    reg.valider_widget({"url_capture": "https://exemple.com/x"}, creation=False)
    verifier(False, "modification des filtres : adresse externe refusée")
except ValueError:
    pass
refuse("nom vide", nom="   ")
refuse("nom trop long", nom="x" * 81)
refuse("hauteur", hauteur="xl")
refuse("affichage", affichage="graphique")
refuse("aucune valeur cochée", valeurs=[])
refuse("compact avec deux valeurs", hauteur="s", valeurs=[{"cle": "a"}, {"cle": "b"}])
verifier(creer(hauteur="s", valeurs=[{"cle": "a"}])["hauteur"] == "s", "compact avec une valeur accepté")
verifier(creer(affichage=None)["affichage"] == "valeurs", "affichage « valeurs » par défaut")
refuse("opérateur d'alerte", valeurs=[{"cle": "a", "alerte": {"op": ">=", "seuil": "3"}}])
refuse("seuil non numérique", valeurs=[{"cle": "a", "alerte": {"op": ">", "seuil": "beaucoup"}}])
refuse("seuil vide", valeurs=[{"cle": "a", "alerte": {"op": "<", "seuil": ""}}])
refuse("alerte « égal à » sur un seuil texte", valeurs=[{"cle": "a", "alerte": {"op": "=", "seuil": "Arrêt"}}])
refuse("alerte sur une valeur texte", valeurs=[{"cle": "d", "alerte": {"op": ">", "seuil": "3"}}])
verifier(creer(valeurs=[{"cle": "d"}])["valeurs"][0]["alerte"] is None, "valeur texte affichée sans alerte")
egal = creer(valeurs=[{"cle": "a", "alerte": {"op": "=", "seuil": "0"}}])
verifier(egal["valeurs"][0]["alerte"] == {"op": "=", "seuil": "0"}, "alerte « égal à » sur un nombre acceptée")
verifier(creer(valeurs=[{"cle": "a", "alerte": {"op": ">", "seuil": "12,5"}}])["valeurs"][0]["alerte"]["seuil"] == "12,5",
         "seuil décimal à virgule accepté")

# ── 5. Bloc déplacé ─────────────────────────────────────────────────────
verifier(reg.url_widget(NOM_TEST, "/test?tab=a&client=7#vue") == "/test?tab=a&client=7#vue",
         "même emplacement : URL capturée conservée")
reg.BLOCS[NOM_TEST] = reg.Bloc(
    appli="test", libelle="Bloc de test", url="/autre?tab=b#ailleurs", type="liste",
    alias=("test.ancien.bloc",),
)
deplace = reg.url_widget("test.ancien.bloc", "/test?tab=a&client=7#vue")
verifier(deplace == "/autre?tab=b&client=7#ailleurs",
         f"bloc déplacé : nouvel emplacement + filtres capturés (obtenu {deplace!r})")
verifier(reg.url_widget("nexiste.pas.du-tout", "/x") is None, "bloc disparu : pas d'URL")

# ── 6. Bloc cliquable : l'indicateur ouvre la page de son objet ─────────
reg.BLOCS["test.tuile.objet"] = reg.Bloc(
    appli="test", libelle="Tuile", url="/test?tab=liste", type="objet",
    valeurs=(("n", "N"),), objet="categorie", lien="/test?tab=liste&cat={objet}",
)
verifier(reg.url_widget("test.tuile.objet", "/test?tab=liste&tri=asc", "carton")
         == "/test?tab=liste&cat=carton&tri=asc",
         "lien : page de l'objet, filtres capturés conservés")
verifier(reg.url_widget("test.tuile.objet", "/test?tab=liste&cat=autre", "carton")
         == "/test?tab=liste&cat=carton",
         "lien : l'objet du widget l'emporte sur l'adresse capturée")
verifier(reg.url_widget("test.tuile.objet", "/test?tab=liste", "frontal:couche")
         == "/test?tab=liste&cat=frontal%3Acouche",
         "lien : objet composé encodé dans l'adresse")
verifier(not [e for e in reg.erreurs_registre() if e.startswith("test.tuile.objet")],
         "lien valide accepté par le registre")
reg.BLOCS["test.tuile.objet"] = reg.Bloc(
    appli="test", libelle="Tuile", url="/test", type="liste", valeurs=(("n", "N"),), lien="/test?cat={objet}",
)
verifier(any("lien sans objet" in e for e in reg.erreurs_registre()), "lien sur un bloc sans objet refusé")
del reg.BLOCS["test.tuile.objet"]
del reg.BLOCS[NOM_TEST]
del reg.APPLIS["test"]

if echecs:
    print("ÉCHEC test_blocs_registre :")
    for e in echecs:
        print("  -", e)
    sys.exit(1)
print(f"test_blocs_registre : OK ({len(reg.BLOCS)} blocs au registre, {len(code)} noms dans le code)")
