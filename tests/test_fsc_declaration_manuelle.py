# -*- coding: utf-8 -*-
"""Déclaration manuelle de l'allégation FSC d'une réception, et correction de sa date.

Cas d'usage : une livraison antérieure à la chaîne de contrôle (le registre
n'importe RVGI qu'à partir de sa date d'entrée), saisie après coup. Les
documents du fournisseur établissent l'allégation, le registre ne peut pas la
constater.

Ce que ce test protège :
1. Sans demande explicite, rien ne change : le registre reste seul juge.
2. Si le registre établit déjà l'allégation demandée, il fait foi.
3. La déclaration est réservée aux rôles de config, refusée aux autres (403).
4. Elle exige une allégation FSC, un certificat et un justificatif écrit.
5. Elle reste distinguable : `fsc_source = declaration_manuelle`, justificatif
   et auteur dans le motif, aucune ligne de registre liée.

Le code est extrait du router par découpage de source : le module entier
tirerait fastapi et toute la base pour une fonction pure.

Lancer : python3 tests/test_fsc_declaration_manuelle.py
"""
import os
import re
import sys

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ECHECS = []


def verifie(condition, libelle):
    print(("  ok   " if condition else "  ECHEC ") + libelle)
    if not condition:
        ECHECS.append(libelle)


class HTTPException(Exception):
    def __init__(self, status_code, detail=""):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def charger():
    src = open(os.path.join(RACINE, "app", "routers", "stock.py"), encoding="utf-8").read()
    m = re.search(r"^def _declaration_manuelle_fsc\(.*?(?=^def )", src, re.S | re.M)
    assert m, "fonction _declaration_manuelle_fsc introuvable"
    ns = {
        "HTTPException": HTTPException,
        "FSC_DECLARATION_MANUELLE_ROLES": frozenset({"superadmin", "direction", "administration"}),
    }
    exec(m.group(0), ns)
    return ns["_declaration_manuelle_fsc"]


def statut(fn, *a, **k):
    try:
        fn(*a, **k)
    except HTTPException as e:
        return e.status_code
    return None


def main():
    decl = charger()
    registre_vide = {"claim": "non_fsc", "certificat": None, "source": "registre",
                     "motif": "Aucune ligne du registre…", "lignes": []}
    admin = {"role": "superadmin", "nom": "Eugene Leconte"}
    body_ok = {"fsc_declaration_manuelle": True,
               "fsc_justificatif": "BL 510028883 · facture 1000008233"}
    args = dict(claim_demande="fsc_mix_credit", certificat_demande="SGSCH-COC-003753")

    print("1. sans demande explicite, le registre reste seul juge")
    r = decl(registre_vide, {}, admin, **args)
    verifie(r is registre_vide, "résultat du registre rendu tel quel")

    print("2. le registre qui établit déjà l'allégation fait foi")
    etabli = {"claim": "fsc_mix_credit", "certificat": "X", "source": "registre",
              "motif": None, "lignes": [7]}
    r = decl(etabli, body_ok, admin, **args)
    verifie(r is etabli, "déclaration ignorée, ligne de registre conservée")

    print("3. rôles")
    verifie(statut(decl, registre_vide, body_ok, {"role": "logistique"}, **args) == 403,
            "logistique refusé (403)")
    verifie(statut(decl, registre_vide, body_ok, {"role": "fabrication"}, **args) == 403,
            "fabrication refusé (403)")
    for role in ("superadmin", "direction", "administration"):
        verifie(statut(decl, registre_vide, body_ok, {"role": role}, **args) is None,
                "%s autorisé" % role)

    print("4. pièces exigées")
    r = decl(registre_vide, body_ok, admin, claim_demande="non_fsc",
             certificat_demande="SGSCH-COC-003753")
    verifie(r is registre_vide, "déclarer « non FSC » ne change rien")
    verifie(statut(decl, registre_vide, body_ok, admin, claim_demande="",
                   certificat_demande="SGSCH-COC-003753") == 400, "allégation vide refusée")
    verifie(statut(decl, registre_vide, body_ok, admin, claim_demande="fsc_mix_credit",
                   certificat_demande=None) == 400, "certificat absent refusé")
    verifie(statut(decl, registre_vide, {"fsc_declaration_manuelle": True,
                                         "fsc_justificatif": "  BL "}, admin, **args) == 400,
            "justificatif trop court refusé")

    print("5. la déclaration reste distinguable")
    r = decl(registre_vide, body_ok, admin, **args)
    verifie(r["claim"] == "fsc_mix_credit", "allégation déclarée retenue")
    verifie(r["certificat"] == "SGSCH-COC-003753", "certificat retenu")
    verifie(r["source"] == "declaration_manuelle", "source = declaration_manuelle")
    verifie("510028883" in r["motif"] and "Eugene Leconte" in r["motif"],
            "justificatif et auteur dans le motif")
    verifie(r["lignes"] == [], "aucune ligne de registre liée")

    print("6. correction de la date de réception")
    src = open(os.path.join(RACINE, "app", "routers", "stock.py"), encoding="utf-8").read()
    m = re.search(r"^def _date_reception_corrigee\(.*?(?=^def )", src, re.S | re.M)
    from datetime import date, datetime
    from typing import Optional
    ns = {"HTTPException": HTTPException, "datetime": datetime, "Optional": Optional}
    exec(m.group(0), ns)
    corr = ns["_date_reception_corrigee"]
    auj = date(2026, 12, 1)
    rec = {"created_at": "2026-12-01T17:42:10", "fsc_source": "declaration_manuelle"}
    verifie(corr("2026-04-24", rec, auj) == "2026-04-24T17:42:10",
            "date du BL posée, heure d'origine gardée")
    verifie(corr("", rec, auj) is None, "date absente : rien ne change")
    verifie(corr("2026-12-01", rec, auj) is None, "même jour : rien ne change")
    verifie(statut(corr, "2026-12-24", rec, auj) == 400, "date future refusée")
    verifie(statut(corr, "2016-04-24", rec, auj) == 400, "année avant 2020 refusée")
    verifie(statut(corr, "24/04/2026", rec, auj) == 400, "format invalide refusé")
    verifie(statut(corr, "2026-04-24", dict(rec, fsc_source="registre"), auj) == 409,
            "réception du registre : date verrouillée (409)")

    print("7. correction de l'heure de scan d'une bobine")
    src = open(os.path.join(RACINE, "app", "routers", "fabrication.py"), encoding="utf-8").read()
    m = re.search(r"^def _scanned_at_corrige\(.*?(?=^@router|^def )", src, re.S | re.M)
    ns = {"HTTPException": HTTPException, "datetime": datetime}
    exec(m.group(0), ns)
    scan = ns["_scanned_at_corrige"]
    now = datetime(2026, 12, 1, 18, 0)
    actuel = "2026-12-01T17:47:12"
    verifie(scan("2026-04-28T09:30", actuel, now) == "2026-04-28T09:30:00",
            "heure du champ datetime-local posée")
    verifie(scan("", actuel, now) is None, "vide : rien ne change")
    verifie(scan("2026-12-01T17:47", actuel, now) is None, "même minute : rien ne change")
    verifie(statut(scan, "2026-12-02T08:00", actuel, now) == 400, "futur refusé")
    verifie(statut(scan, "2019-04-28T09:30", actuel, now) == 400, "avant 2020 refusé")
    verifie(statut(scan, "28/04/2026 09:30", actuel, now) == 400, "format invalide refusé")

    print()
    if ECHECS:
        print("%d échec(s)" % len(ECHECS))
        sys.exit(1)
    print("Tous les contrôles passent.")


if __name__ == "__main__":
    main()
