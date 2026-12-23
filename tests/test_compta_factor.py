# -*- coding: utf-8 -*-
"""Import Factor de MyCompta (app/services/compta_factor.py).

Ce que ce test protège :

1. **Chaque relevé a son journal et son compte**, reconnus par (code vendeur,
   codification) dans les lignes — les quatre valeurs de la comptabilité.
2. **Rien ne disparaît en silence** : réserves (REB, REA), achats de factures
   passés dans l'autre relevé et vendeurs inconnus sont listés, et signalés
   s'ils ne sont repris nulle part.
3. **Un compte douteux se voit** : SIRET, doublon, nom tronqué, compte absent.

Données synthétiques : les relevés réels contiennent des données clients.
"""
import importlib
import sqlite3
import sys

sys.path.insert(0, ".")

from app.services import compta_factor as f

ENTETES = [
    "Code vendeur", "Nom vendeur", "Date comptable de l’écriture", "Libellé condensé",
    "Montant du débit", "Montant du crédit", "Données de l’acheteur concerné par l’opération",
    "Complément sur l’acheteur concerné par l’opération",
    "Codification du compte concerné par la contrepartie de l’écriture",
    "Codification du compte de l’écriture",
]
COMPTES = [
    {"libelle_key": "achat de factures", "numero_compte": "519320000000"},
    {"libelle_key": "virement en votre faveur", "numero_compte": "580000000000"},
]
ACHETEURS = [
    {"code_vendeur": "98", "identifiant": "467DUPONT", "raison_sociale": "DUPONT"},
    {"code_vendeur": "98", "identifiant": "12345678900011", "raison_sociale": "DURAND"},
    {"code_vendeur": "98", "identifiant": "467DURAND", "raison_sociale": "DURAND"},
    {"code_vendeur": "98", "identifiant": "467MARTIN1", "raison_sociale": "MARTIN"},
    {"code_vendeur": "98", "identifiant": "467MARTIN2", "raison_sociale": "MARTIN"},
    {"code_vendeur": "98", "identifiant": "467MARTINLILLE", "raison_sociale": "MARTIN/59000 LILLE"},
    {"code_vendeur": "98", "identifiant": "467SFA", "raison_sociale": "SOCIETE FRANCAISE ASSAINISSEMENT"},
    {"code_vendeur": "98", "identifiant": "467IDL", "raison_sociale": "ID LOGISTICS"},
]


def _releves():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    m = importlib.import_module("app.core.migrations.2026_12_23_compta_releves_factor")
    m.appliquer(conn)
    m.appliquer(conn)
    return [dict(r) for r in conn.execute("SELECT * FROM compta_releves_factor ORDER BY id")]


def _l(code, codif, lib, debit="", credit="", acheteur="", complement=""):
    return [code, "SIFA", "14/12/2026", lib, debit, credit, acheteur, complement, "CHQ", codif]


def _t(*tables):
    corr = f.Correspondances(_releves(), COMPTES, ACHETEURS)
    return f.transformer([(f"f{i}.csv", [ENTETES, *t]) for i, t in enumerate(tables)], corr)


def _point(acheteur, complement=""):
    r = _t([_l("98", "CAF", "Virement Encaissé", credit="10", acheteur=acheteur, complement=complement)])["releves"][0]
    return r["rows"][0]["compte"], (r["points"] or [{}])[0].get("motif"), r["bloque"]


def test_quatre_releves_journal_et_compte():
    res = _t(*[[_l(c, k, "Virement en votre faveur", debit="4500,5")]
               for c, k in (("98", "CAF"), ("98", "CCV"), ("100", "CAF"), ("100", "CCV"))])
    assert [(r["code_vendeur"], r["codification"], r["journal"], r["compte"]) for r in res["releves"]] == [
        ("98", "CAF", "VLF", "519320000000"), ("98", "CCV", "BVF", "512320000000"),
        ("100", "CAF", "VLF", "519330000000"), ("100", "CCV", "BVC", "512330000000")]
    assert res["ecartees"] == []


def test_ecritures_et_format_cw():
    r = _t([_l("98", "CCV", "Virement en votre faveur", debit="4500,5")])["releves"][0]
    assert r["cw_text"].split("\n") == [
        "14/12/2026\t98\t580000000000\tVirement en votre faveur\t4500.5\t0",
        "14/12/2026\t98\t512320000000\tVirement en votre faveur\t0\t4500.5"]
    assert (r["total_debit"], r["total_credit"], r["bloque"]) == (4500.5, 0, False)


def test_un_fichier_melange_est_separe():
    res = _t([_l("98", "CAF", "Virement Encaissé", credit="10", acheteur="DUPONT/75001 PARIS"),
              _l("98", "CCV", "Virement en votre faveur", debit="5")])
    assert [r["codification"] for r in res["releves"]] == ["CAF", "CCV"]


def test_achat_de_factures_une_seule_fois():
    res = _t([_l("98", "CAF", "Achat de Factures No 24", debit="800")],
             [_l("98", "CCV", "Achat de Factures No 24", credit="800")])
    caf, ccv = res["releves"]
    assert caf["nb_lignes"] == 0 and [x["compte"] for x in ccv["rows"]] == ["519320000000", "512320000000"]
    e = res["ecartees"][0]
    assert (e["motif"], e["nb"], e["nb_sans_miroir"]) == ("meme_compte", 1, 0)


def test_achat_de_factures_export_prend_le_compte_export():
    r = _t([_l("100", "CCV", "Achat de Factures No 7", credit="800")])["releves"][0]
    assert [x["compte"] for x in r["rows"]] == ["519330000000", "512330000000"]


def test_reserves_ecartees_et_miroir_verifie():
    reb = _l("98", "REB", "Ajustement", debit="1397,96")
    e = _t([reb], [_l("98", "CCV", "Ajustement", credit="1397,96")])["ecartees"][0]
    assert (e["codification"], e["motif"], e["nb_sans_miroir"]) == ("REB", "codification", 0)
    assert _t([reb])["ecartees"][0]["nb_sans_miroir"] == 1


def test_un_miroir_ne_sert_qu_une_fois():
    reb = _l("98", "REB", "Ajustement", debit="10")
    assert _t([reb, reb], [_l("98", "CCV", "Ajustement", credit="10")])["ecartees"][0]["nb_sans_miroir"] == 1


def test_vendeur_inconnu_signale():
    res = _t([_l("77", "CAF", "Virement Encaissé", credit="10", acheteur="DUPONT")])
    assert res["releves"] == [] and res["ecartees"][0]["motif"] == "vendeur_inconnu"


def test_comptes_acheteur():
    assert _point("DUPONT/75001 PARIS") == ("467DUPONT", None, False)
    # un vrai compte passe avant un SIRET enregistré pour le même nom
    assert _point("DURAND/59000 LILLE") == ("467DURAND", None, False)
    assert _point("MARTIN/75001 PARIS") == ("467MARTIN2", "doublon", False)
    assert _point("MARTIN/59000 LILLE") == ("467MARTINLILLE", None, False)
    assert _point("SOCIETE FRANCAISE ASSAINISSEMENT S/75343") == ("467SFA", "nom_rapproche", False)
    assert _point("ID LOGISTICS SELECTIVE/59000") == ("", "acheteur_inconnu", True)
    assert _point("INCONNU/1", "Siret: 399281468 00039 Client 9") == ("39928146800039", "siret", False)


def test_reference_de_reglement_n_est_pas_un_siret():
    assert _point("INCONNU/1", "F26090193 N°RGL 26120226313500") == ("", "acheteur_inconnu", True)


def test_siret_retenu_pour_les_autres_lignes_du_client():
    res = _t([_l("98", "CCV", "Encaissement", credit="10", acheteur="INCONNU/1", complement="FNA 26")],
             [_l("98", "CAF", "Virement Encaissé", credit="10", acheteur="INCONNU/1", complement="Siret: 399281468 00039")])
    assert {r["rows"][0]["compte"] for r in res["releves"]} == {"39928146800039"}


def test_libelle_sans_compte_bloque():
    r = _t([_l("98", "CCV", "Ajustement Réserve BIS (Retrait)", credit="10")])["releves"][0]
    assert r["bloque"] and r["points"][0]["nom"] == "Ajustement Réserve BIS (Retrait)"


def test_meme_releve_depose_deux_fois():
    t = [_l("98", "CCV", "Virement en votre faveur", debit="5")]
    assert all(r["en_double"] for r in _t(t, t)["releves"])


def test_colonne_absente_nommee():
    try:
        f.lire_lignes([ENTETES[:-1], ["98"]])
    except f.FactorIllisible as e:
        assert "Codification du compte de l'écriture." in str(e)
    else:
        raise AssertionError("fichier sans codification accepté")


if __name__ == "__main__":
    for nom, t in sorted(globals().items()):
        if nom.startswith("test_") and callable(t):
            t()
            print("ok", nom)
