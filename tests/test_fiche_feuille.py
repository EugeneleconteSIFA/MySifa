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
    # La charge se lit dans fceLirePayload depuis qu'elle sert aussi à l'OF.
    payload = set(re.findall(r"[tnib]v\('(fce-[a-z0-9-]+)'\)", _bloc("function fceLirePayload", "\nfunction ")))
    assert len(payload) > 60, "charge d'enregistrement introuvable : %d champs" % len(payload)
    absents = sorted(payload - ids)
    assert not absents, "champs enregistrés absents de la feuille : %s" % absents
    print("  OK  les %d champs enregistrés existent sur la feuille" % len(payload))

    # Une vraie fiche ne déclenche aucun relevé de valeur : seuls les
    # marqueurs « §colonne§ » le font.
    releve = []
    fiche_pdf.generate_fiche_pdf({"reference": "914/0001", "eti_laize": 67.54}, _releve=releve)
    assert releve == [], releve
    assert fiche_pdf.generate_fiche_pdf({"reference": "914/0001"})[:5] == b"%PDF-"
    print("  OK  une fiche réelle n'est pas prise pour un marqueur")

    for c in cases:
        assert c["x"] >= 0 and c["x"] + c["l"] <= fiche_pdf._MODELE_L, c
        assert c["y"] >= 0 and c["y"] + c["h"] <= fiche_pdf._MODELE_H, c
    for i, a in enumerate(cases):
        for b in cases[i + 1:]:
            large = min(a["x"] + a["l"], b["x"] + b["l"]) - max(a["x"], b["x"])
            haut = min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
            assert large <= 1 or haut <= 1.5, (a["cle"], b["cle"])
    print("  OK  aucune case ne sort de la feuille ni n'en recouvre une autre")

    # Écriture d'Access (22/12/2026) : réels en simple précision, dates ISO.
    assert fiche_pdf._v(46.56800079345703) == "46,568"
    assert fiche_pdf._v(1.7000000476837158) == "1,7"
    assert fiche_pdf._v(110.0) == "110" and fiche_pdf._v(0.0) == "0" and fiche_pdf._v(None) == ""
    assert fiche_pdf._date("2026-04-13") == "13/04/2026"
    assert fiche_pdf._milliers(8000) == "8 000"

    # 1027/0008 : la bobine (colonne laize_optimale, 470) s'imprime sous
    # « L. optionnelle », l'autre (464) sous « Laize optimale ».
    import io
    import pdfplumber
    longue = "ATTENTION : bobines bien serrées, sans raccord. " * 12
    pdf = pdfplumber.open(io.BytesIO(fiche_pdf.generate_fiche_pdf({
        "reference": "1027/0008", "laize_optimale": 470.0, "laize_optionnelle": 464.0,
        "particularite": longue, "remarque": longue})))
    texte = pdf.pages[0].extract_text()
    assert re.search(r"Laize optimale\s*:\s*464\s+L\. optionnelle\s*:\s*470", texte), texte
    tout = " ".join(" ".join(pg.extract_text() for pg in pdf.pages).split())
    assert len(pdf.pages) == 2 and tout.count("sans raccord.") == 24, tout
    print("  OK  écriture des nombres, laizes, textes longs imprimés en entier")

    # Les libellés sont écrits par l'écran, dans la police des cases : le
    # modèle les fournit, et la taille ne passe plus par cqw (zoom de Safari).
    from app.services import of_pdf_generator
    libelles = {t["t"] for t in fiche_pdf.cases_du_modele()["textes"]}
    assert {"Fiche technique", "Rayons", "REMARQUES"} <= libelles, libelles
    assert not any("§" in t for t in libelles), libelles
    assert {"Matière", "Terminé :"} <= {t["t"] for t in of_pdf_generator.cases_du_modele()["textes"]}
    assert os.path.isfile(os.path.join(RACINE, "data", "of_modele_fond.png"))
    js = open(os.path.join(RACINE, "static", "mysifa_prod_core.js"), encoding="utf-8").read()
    assert js.count("cqw") - js.count("var(--fu,1cqw)") <= 1, "taille de feuille en cqw"
    print("  OK  libellés écrits par l'écran, OF et fiche")

    print("\nTous les cas passent.")


if __name__ == "__main__":
    main()
