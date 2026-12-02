"""Feuille modifiable de la fiche technique (01/12/2026).

Les cases de l'écran sont relevées par le générateur du PDF lui-même
(app/services/fiche_pdf.cases_du_modele). Ce test vérifie :
  - que chaque case relevée a sa correspondance dans FCE_FEUILLE
    (static/mysifa_prod_core.js), et l'inverse ;
  - que toute colonne envoyée à l'enregistrement existe dans l'affichage
    feuille (sinon elle partirait à NULL) ;
  - que le relevé ne laisse aucun marqueur dans un PDF normal.

Lancer : python3 tests/test_fiche_feuille.py
"""
import os
import re
import sys

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

from app.services import fiche_pdf  # noqa: E402

JS = open(os.path.join(RACINE, "static", "mysifa_prod_core.js"), encoding="utf-8").read()


def _bloc(debut, fin="};"):
    i = JS.index(debut)
    return JS[i:JS.index(fin, i)]


def main():
    cases = fiche_pdf.cases_du_modele()["cases"]
    cles = [c["cle"] for c in cases]
    assert len(cles) == len(set(cles)), "case relevée deux fois"

    feuille = dict(re.findall(r"([a-z0-9_]+):'([^']+)'", _bloc("const FCE_FEUILLE")))
    manquantes = [k for k in cles if k not in feuille]
    assert not manquantes, "cases sans correspondance dans FCE_FEUILLE : %s" % manquantes
    orphelines = [k for k in feuille if k not in cles]
    assert not orphelines, "FCE_FEUILLE porte des cases que le PDF ne dessine pas : %s" % orphelines
    print("  OK  %d cases, toutes reliées" % len(cles))

    ids = set()
    for v in feuille.values():
        p = v.split(":")
        ids.add(p[2] if p[0] == "ref" else p[0])
    # Hors fiche imprimée : section au-dessus de la feuille.
    ids |= {"fce-desig", "fce-client", "fce-matiere", "fce-notes"}
    i = JS.index("async function saveFicheEdit")
    payload = set(re.findall(r"[tnibv]v\('(fce-[a-z0-9-]+)'\)", JS[i:JS.index("try{", i)]))
    absents = sorted(payload - ids)
    assert not absents, "champs enregistrés absents de la feuille : %s" % absents
    print("  OK  les %d champs enregistrés existent sur la feuille" % len(payload))

    # Une vraie fiche ne déclenche aucun relevé de valeur : seuls les
    # marqueurs « §colonne§ » le font.
    releve = []
    fiche_pdf.generate_fiche_pdf({"reference": "914/0001", "eti_laize": 67.54}, _releve=releve)
    assert [r["cle"] for r in releve] == ["particularite"], releve
    assert fiche_pdf.generate_fiche_pdf({"reference": "914/0001"})[:5] == b"%PDF-"
    print("  OK  une fiche réelle n'est pas prise pour un marqueur")

    print("\nTous les cas passent.")


if __name__ == "__main__":
    main()
