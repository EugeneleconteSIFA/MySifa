"""Remise en forme des désignations de produits finis (app/services/pf_libelles.py).

Typographie seule : le sens ne change pas, les préfixes de conditionnement
restent, un second passage ne change rien. Cas tirés des désignations réelles.

    python3 tests/test_pf_libelles.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services.pf_libelles import normaliser  # noqa: E402
from app.services.rvgi_produits import designation_provisoire  # noqa: E402

CAS = [
    ("ETIQUETTE 105X148MM", "Etiquette 105 x 148 mm"),
    ("Etiq.30 x 10 mm, | EAN Tatoo 009 Star | EAN 3614226151506 Grade C",
     "Etiquette 30 x 10 mm | EAN Tatoo 009 Star | EAN 3614226151506 Grade C"),
    ("Eiquette 100 x 70 mm, perfo inter-étiquette", "Etiquette 100 x 70 mm, perfo inter-étiquette"),
    ("PL135.000/Etiq 106 x 152,4 mm | Thermique Eco Perm., M. 40, Enr. Ext. | Bobine 1.250 étiquettes - cartons de 5 000 étiq.",
     "PL135.000/Etiquette 106 x 152,4 mm | Thermique Eco Perm., M. 40, Enr. Ext. | Bobine 1.250 étiquettes - cartons de 5 000 étiq."),
    ("B/10.000/Etiq. 50 x 38.4 mm.", "B/10.000/Etiquette 50 x 38,4 mm"),
    ("C5040/Etiq. 54.5x38.1 mm, Spot au verso | Thermique Eco Blanc Permanent.",
     "C5040/Etiquette 54,5 x 38,1 mm, Spot au verso | Thermique Eco Blanc Permanent."),
    ("B200/ Etiquette ronde de diamètre 40 mm, | Velin Fluo Rouge Perm., M.76, Ext., | Bobine de 200 Etiquettes",
     "B200/Etiquette ronde de diamètre 40 mm | Velin Fluo Rouge Perm., M. 76, Ext. | Bobine de 200 Etiquettes"),
    ("Etiquette 148 x 210 mm  | PE Blanc 75µ, Permanent, M. 152, Enr. Ext. | Bobine de 800 étiquettes",
     "Etiquette 148 x 210 mm | PE Blanc 75µ, Permanent, M. 152, Enr. Ext. | Bobine de 800 étiquettes"),
    ("C2\\Bobine 170 mm x 360 ml, Thermique Eco | , Sans Impression, M.76",
     "C2\\Bobine 170 mm x 360 ml, Thermique Eco | Sans Impression, M. 76"),
    ("Etiquette 60 x 85 mm.  | Velin Permanent.  | Bobine de 400 étiquettes, M. 76, Enr. Ext. P.A.",
     "Etiquette 60 x 85 mm | Velin Permanent. | Bobine de 400 étiquettes, M. 76, Enr. Ext. P.A."),
    # Déjà propre : rien ne bouge.
    ("Etiquette 90 x 80 mm, Perfo. | Thermique Eco Perm., M. 40, Enr. Ext. | Bobine de 2 500 étiquettes",
     "Etiquette 90 x 80 mm, Perfo. | Thermique Eco Perm., M. 40, Enr. Ext. | Bobine de 2 500 étiquettes"),
    # Ni « Etiquettes » au pluriel, ni « Etiq.thermique » ne sont des abréviations à reprendre.
    ("Etiquettes 20 x 20 mm, 1 couleur recto.", "Etiquettes 20 x 20 mm, 1 couleur recto."),
    ("Repiquage 100X50 mm,", "Repiquage 100 x 50 mm"),
    ("", ""),
]


def test_normaliser():
    for avant, attendu in CAS:
        obtenu = normaliser(avant)
        assert obtenu == attendu, "%r\n  attendu %r\n  obtenu  %r" % (avant, attendu, obtenu)
        assert normaliser(obtenu) == obtenu, "non idempotent : %r" % obtenu


def test_designations_de_remplissage():
    for d in ("Production", "Production | 66 cartons", "Production | 2026-05-29 | (Palette de 211 Cartons)",
              "Inventaire", "Sous-traitance | lot 4", "", "245/0145"):
        assert designation_provisoire(d, "245/0145"), d
    for d in ("Etiquette 100 x 70 mm", "Productions spéciales 40 x 40 mm"):
        assert not designation_provisoire(d, "245/0145"), d


if __name__ == "__main__":
    test_normaliser()
    test_designations_de_remplissage()
    print("OK")
