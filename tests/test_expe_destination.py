"""
MyExpé — comparateur de tarifs vers l'étranger.

Ce que ce test verrouille :

- un pays se reconnaît par son code ISO ou son nom, accents et casse ignorés ;
- en France, la recherche reste code postal puis département ;
- à l'étranger, elle essaie le code postal complet, la zone à deux chiffres
  préfixée du code pays (BE10), puis le pays entier, et jamais un département ;
- un code postal belge en 10xx ne tombe pas sur le département français 10 ;
- le comparateur rend le prix d'une grille belge à la bonne tranche de mètres
  plancher, et ne le rend pas pour une destination française.

Lancer : python3 tests/test_expe_destination.py
"""

import _base_temporaire  # noqa: F401  — base jetable, avant tout le reste

import database  # noqa: E402,F401  — toujours avant tout app.*
from database import get_db  # noqa: E402
from app.services import expe_destination as D  # noqa: E402

ECHECS = []


def check(label, obtenu, attendu=True):
    ok = obtenu == attendu
    print(("ok   " if ok else "KO   ") + label.ljust(64)
          + ("" if ok else f"{obtenu!r}   attendu {attendu!r}"))
    if not ok:
        ECHECS.append(label)


# ─── Pays ────────────────────────────────────────────────────────────
check("code ISO", D.code_pays("be"), "BE")
check("nom français", D.code_pays("Belgique"), "BE")
check("nom accentué, autre langue", D.code_pays("België"), "BE")
check("Pays-Bas", D.code_pays("pays-bas"), "NL")
check("pays inconnu", D.code_pays("Atlantide"), None)
check("vide", D.code_pays(""), None)
check("pays par défaut", D.code_pays_defaut(), "FR")

# ─── Zones ───────────────────────────────────────────────────────────
fr = D.zones_tarif("59100", "FR")
check("France : CP puis département", fr["zones"], [("code_postal", "59100"), ("departement", "59")])
check("Corse", D.zones_tarif("20000", "FR")["departement"], "2A")
be = D.zones_tarif("1000", "BE")
check("Belgique : CP, zone, pays", be["zones"],
      [("code_postal", "BE1000"), ("zone_intl", "BE10"), ("zone_intl", "BE"), ("pays", "BE")])
check("Belgique : aucun département", be["departement"], None)
check("préfixe tapé « B-1000 »", D.zones_tarif("B-1000", "BE")["zone"], "BE10")
check("préfixe tapé « BE 1000 »", D.zones_tarif("BE 1000", "BE")["zone"], "BE10")
check("code néerlandais avec lettres", D.zones_tarif("1012 AB", "NL")["zones"][0], ("code_postal", "NL1012AB"))
check("sans pays : pays par défaut", D.zones_tarif("75011")["pays"], "FR")

# ─── Comparateur ─────────────────────────────────────────────────────
from app.routers.expe_departs import _calculer_comparateur  # noqa: E402

with get_db() as conn:
    trp = conn.execute(
        """INSERT INTO expe_transporteurs (nom, zone_messagerie, actif, created_at, updated_at)
           VALUES ('Test Benelux', 1, 1, '2026-12-15', '2026-12-15')"""
    ).lastrowid
    for zt, zv, tmin, tmax, prix in (
        ("zone_intl", "BE10", 0, 0.4, 109.2),
        ("zone_intl", "BE10", 0.401, 0.8, 127.92),
        ("departement", "10", 0, 0.8, 999.0),  # Aube : ne doit jamais servir pour la Belgique
    ):
        conn.execute(
            """INSERT INTO expe_tarifs (transporteur_id, type_envoi, base_calcul, zone_type,
                   zone_valeur, tranche_min, tranche_max, prix, unite, actif, created_at)
               VALUES (?, 'messagerie', 'metre_plancher', ?, ?, ?, ?, ?, 'forfait', 1, '2026-12-15')""",
            (trp, zt, zv, tmin, tmax, prix),
        )
    conn.commit()

    def prix(cp, pays, nb_pal):
        dest = D.zones_tarif(cp, pays)
        elig, _ = _calculer_comparateur(conn, 0, nb_pal, dest["departement"] or "", cp,
                                        "messagerie", dest["zones"])
        return [e["prix_base_ht"] for e in elig if e["transporteur_id"] == trp]

    check("Bruxelles, 1 palette", prix("1000", "BE", 1), [109.2])
    check("Bruxelles, 2 palettes", prix("1050", "BE", 2), [127.92])
    check("Aube, 1 palette : tarif français", prix("10000", "FR", 1), [999.0])
    check("Anvers (BE20) : aucune grille", prix("2000", "BE", 1), [])

if ECHECS:
    print(f"\n{len(ECHECS)} échec(s)")
    raise SystemExit(1)
print("\nTout est vert.")
