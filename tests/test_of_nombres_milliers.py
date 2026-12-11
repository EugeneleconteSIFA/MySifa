"""Nombres à milliers des PDF d'OF (11/12/2026) : lecture et reprise."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import database  # noqa: F401  (d'abord, toujours)
from app.services.of_reprise_nombres import corrections_du_texte
import re

TEXTE = ("Quantité étiq. 3 850 000\nQuantité bobines 3 080,00\n"
         "Qté : 12,5 g Qté totale 1 368,3 kg\nMétrage 119 231\n")


def lire(cle, texte=TEXTE):
    from app.routers.of_import import _PATTERNS, _normalize_field  # FastAPI requis (CI)
    m = re.search(_PATTERNS[cle], texte, re.IGNORECASE | re.MULTILINE)
    return _normalize_field(cle, m.group(1)) if m else None


def test_lecture():
    assert lire("qte_bobines") == 3080.0
    assert lire("qte_adhesif_kg") == 1368.3
    assert lire("qte_bobines", "Quantité bobines 40,00\n") == 40.0
    assert lire("qte_bobines", "Quantité bobines 812\nX") == 812.0
    assert lire("qte_bobines", "Quantité bobines 17 010,00") == 17010.0
    assert lire("qte_etiquettes") == 3850000


def test_reprise_seulement_sur_l_ancienne_lecture():
    assert corrections_du_texte(TEXTE, {"qte_bobines": 3.0}) == {"qte_bobines": 3080.0}
    # Corrigé depuis par l'ADV : on ne touche pas.
    assert corrections_du_texte(TEXTE, {"qte_bobines": 3000.0}) == {}
    # Nombre sans milliers : rien à faire.
    assert corrections_du_texte("Quantité bobines 40,00\n", {"qte_bobines": 40.0}) == {}


if __name__ == "__main__":
    test_lecture(); test_reprise_seulement_sur_l_ancienne_lecture(); print("OK")
