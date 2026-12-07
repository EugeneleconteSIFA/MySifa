# -*- coding: utf-8 -*-
"""Feuille aide conducteur : valeurs reprises de la fiche et palettes prévues.

Lancer : python3 -m pytest tests/test_feuille_aide_conducteur.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services.feuille_aide_conducteur import (  # noqa: E402
    _etiq_par_bobine, construire, fnum, generer_pdf,
)

# 38/0004 - COHESIO1 - L470, valeurs de la base au 07/12/2026.
FICHE = {
    "reference": "38/0004 - COHESIO1 - L470", "machine": "COHESIO 1",
    "mandrin_dia": "Tube 1500x76", "mandrin_longueur": 63.2, "outil1_nb_front": 7,
    "mod_longueur": 133.35, "mod_laize": 63.5, "eti_laize": 60.0, "eti_longueur": 130.0,
    "enroulement": "Exterieur", "nb_etiq_bobin": 3000, "nb_bobines_carton": 4,
    "nb_au_sol": 1, "nb_etage": 4, "cartons": "Carton 385 x 385 x 260 mm",
    "conditionnement": "Bobine de 3.000 étiquettes", "cales_sachets": "CRAFT",
    "palette_type": "Perdue", "palette_nb_cartons_sol": 6,
    "palette_nb_cartons_hauteur": 5, "palette_hauteur_max": 1.399999976158142,
    "remarque": "NE PAS INSTALLER LE CHARGEUR DE MANDRINS",
}
OF = {"of_numero": "9933054", "reference": "38/0004", "qte_etiquettes": 1449000,
      "qte_bobines": 483.0, "nb_cartons": 121, "delai_client": "13/01/2027"}


def test_valeurs_de_la_fiche():
    d = construire(FICHE, OF, {"client": "ARTENAY BAR", "machine_nom": "Cohésio 1"})
    assert d["fronts"] == 7
    assert d["module_longueur"] == "133,35 mm"
    assert d["module_largeur"] == "63,5 mm"
    assert d["bob_carton"] == 4
    assert d["cart_palette"] == 30 and d["cart_etages"] == 5
    assert d["hauteur_max"] == "1,4 m"
    assert d["machine"] == "Cohésio 1"


def test_palettes_prevues_et_reliquat():
    d = construire(FICHE, OF)
    assert d["nb_palettes"] == 5
    assert [p["cartons"] for p in d["palettes"]] == [30, 30, 30, 30, 1]
    # 483 bobines au total : la dernière palette porte le reste, pas 4.
    assert sum(p["bobines"] for p in d["palettes"]) == 483


def test_sans_of_pas_de_palettes_devinees():
    d = construire(FICHE)
    assert d["palettes"] == [] and d["nb_palettes"] is None


def test_etiquettes_par_bobine():
    assert _etiq_par_bobine({"conditionnement": "Bobine de 1 000 étiquettes"}, {}) == 1000
    assert _etiq_par_bobine({"conditionnement": "Bobine de 3.000 étiquettes"}, {}) == 3000
    # Un paravent n'a pas d'étiquettes par bobine.
    assert _etiq_par_bobine({"conditionnement": "Paravent de 1 000 plis de 1 étiquette"}, {}) is None
    assert _etiq_par_bobine({}, {"qte_etiquettes": 3875000, "qte_bobines": 15500}) == 250


def test_fnum():
    assert fnum(22.56) == "22,56"
    assert fnum(1449000) == "1 449 000"
    assert fnum(1.649999976158142) == "1,65"


def test_pdf_genere():
    for d in (construire(FICHE, OF), construire(FICHE), construire({}, OF)):
        pdf = generer_pdf(d)
        assert pdf.startswith(b"%PDF")
