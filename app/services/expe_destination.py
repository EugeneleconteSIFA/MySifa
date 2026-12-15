"""MyExpé — d'une destination (pays + code postal) aux zones d'une grille tarifaire.

Le comparateur cherche un prix zone par zone, de la plus précise à la plus
large. En France : code postal, puis département. À l'étranger, les grilles
transporteur découpent le pays par les premiers chiffres du code postal
(« BE10 », « NL30 ») : la recherche essaie le code postal complet, puis ce
préfixe à deux caractères, puis le pays entier. Chaque zone étrangère porte le
code ISO en tête, pour qu'un code postal belge en 10xx ne tombe jamais sur le
département français 10.

Les pays reconnus et leurs libellés vivent dans `EXPE_PAYS_DESTINATION`
(config) ; le pays par défaut dans `EXPE_DEVIS_PAYS_DEFAUT`.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Optional

from config import EXPE_DEVIS_PAYS_DEFAUT, EXPE_PAYS_DESTINATION


def _cle(txt) -> str:
    s = unicodedata.normalize("NFKD", str(txt or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z]", "", s.lower())


def pays_destination() -> list[tuple[str, str]]:
    """(code ISO, libellé affiché) de chaque pays reconnu, dans l'ordre de config."""
    return [(code, libs[0]) for code, libs in EXPE_PAYS_DESTINATION.items()]


def code_pays(valeur) -> Optional[str]:
    """Code ISO d'un pays saisi en code (« BE ») ou en toutes lettres
    (« Belgique », « belgium »). None si non reconnu."""
    cle = _cle(valeur)
    if not cle:
        return None
    for code, libs in EXPE_PAYS_DESTINATION.items():
        if cle == code.lower() or any(cle == _cle(l) for l in libs):
            return code
    return None


def code_pays_defaut() -> str:
    return code_pays(EXPE_DEVIS_PAYS_DEFAUT) or next(iter(EXPE_PAYS_DESTINATION), "FR")


def libelle_pays(code: str) -> str:
    libs = EXPE_PAYS_DESTINATION.get(code or "")
    return libs[0] if libs else (code or "")


def deduire_departement(cp: str) -> str:
    """Département français depuis le code postal (Corse, DOM, cas général)."""
    cp = (cp or "").strip().upper()
    if len(cp) < 2:
        return cp
    if cp.startswith("97") and len(cp) >= 3:
        return cp[:3]
    if cp.startswith("20") and len(cp) == 5 and cp.isdigit():
        return "2A" if int(cp) <= 20190 else "2B"
    return cp[:2]


def code_postal_etranger(cp: str, code: str) -> str:
    """Code postal sans espace ni tiret, et sans le préfixe pays s'il a été
    tapé (« B-1000 », « BE 1000 », « 1012 AB » -> « 1000 », « 1012AB »)."""
    s = re.sub(r"[\s\-.]", "", str(cp or "").upper())
    if s.startswith(code) and len(s) > len(code):
        s = s[len(code):]
    elif code == "BE" and s.startswith("B") and s[1:].isdigit():
        s = s[1:]
    return s


def zones_tarif(cp: str, code: Optional[str] = None) -> dict:
    """Zones à essayer, de la plus précise à la plus large.

    Rend {pays, zones: [(zone_type, zone_valeur)], departement, zone}.
    `departement` n'est renseigné qu'en France, `zone` (préfixe) qu'ailleurs.
    """
    code = code or code_pays_defaut()
    cp = (cp or "").strip()
    if code == "FR":
        dept = deduire_departement(cp)
        return {"pays": code, "zones": [("code_postal", cp), ("departement", dept)],
                "departement": dept, "zone": None}
    c = code_postal_etranger(cp, code)
    zones = []
    if c:
        zones.append(("code_postal", code + c))
        if len(c) >= 2:
            zones.append(("zone_intl", code + c[:2]))
    zones += [("zone_intl", code), ("pays", code)]
    return {"pays": code, "zones": zones, "departement": None,
            "zone": code + c[:2] if len(c) >= 2 else code}
