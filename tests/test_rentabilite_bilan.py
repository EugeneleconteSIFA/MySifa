"""Bilan de la Rentabilité : écarts, causes, clients et prix à viser.

    python3 tests/test_rentabilite_bilan.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.services import rentabilite_bilan as bl          # noqa: E402

FAIL = []


def check(nom, ok, detail=""):
    print(("  ok  " if ok else "  KO  ") + nom, "" if ok else detail)
    if not ok:
        FAIL.append(nom)


S = {"mb_pct": 40, "cout_horaire": 325}


def cde(i, pv=1000.0, matiere=450.0, h=1.0, calage=0.2, arrets=0.1, client="A", **plus):
    mb = pv - matiere
    return {"planning_entry_id": i, "client": client, "reference": str(i), "date": "2026-12-01", "etat": "complet",
            "prix_attendu": False, "prix_vente": pv, "marge_brute": mb, "heures": h, "qte": 100000,
            "mb_pct": {"probable": mb / pv * 100}, "cout_horaire": {"probable": mb / h},
            "repartition": {"couts": {"cout_matiere": matiere, "cout_transport": 0}, "estimes": [],
                            "temps": {"calage": calage, "production": h - calage - arrets, "arrets": arrets}}, **plus}


bonnes = [cde(i, client=f"C{i}") for i in range(5)]
print("Écarts et causes, mode Réel")
chere = cde(10, matiere=900.0, client="SODEBO")
r = bl.construire([chere, bonnes[0]], bonnes + [chere], S)["reel"]
m = r["mb_pct"]
check("écart : 100 € de marge, 400 € attendus", m["moins"]["lignes"][0]["ecart"] == -300, m)
check("cause : la matière, 90 % contre 45", (m["moins"]["lignes"][0]["cause"]["cle"], m["moins"]["lignes"][0]["cause"]["valeur"],
      m["moins"]["lignes"][0]["cause"]["repere"]) == ("cout_matiere", 90.0, 45.0), m["moins"])
check("total = moins + plus", m["total"] == m["moins"]["total"] + m["plus"]["total"] and m["nb"] == 2, m)
check("commande dans l'habitude : rien ne ressort", m["plus"]["lignes"][0]["cause"] is None, m["plus"])
lente = cde(11, h=3.0, calage=0.6, arrets=1.6)
c = bl.construire([lente], bonnes, S)["reel"]["cout_horaire"]["moins"]["lignes"][0]
check("marge par heure : 550 € − 3 h × 325", c["ecart"] == -425, c)
check("cause : les arrêts, pas le calage", c["cause"]["cle"] == "arrets" and round(c["cause"]["valeur"]) == 53, c)
c = bl.construire([cde(12, matiere=1100.0)], bonnes, S)["reel"]["cout_horaire"]["moins"]["lignes"][0]
check("marge négative : vendu sous ses coûts", c["cause"]["cle"] == "perte", c)
c = bl.construire([chere], bonnes[:4], S)["reel"]["mb_pct"]["moins"]["lignes"][0]
check("moins de cinq réussies : pas d'habitude inventée", c["cause"] is None, c)
est = cde(13, matiere=900.0)
est["repartition"]["estimes"] = ["cout_matiere"]
c = bl.construire([est], bonnes, S)["reel"]["mb_pct"]["moins"]["lignes"][0]
check("matière estimée : gardée, et dite", c["cause"]["libelle"] == "Matière estimée", c)
est["repartition"] = {**est["repartition"], "couts": {"cout_matiere": 450.0, "cout_transport": 450.0}, "estimes": ["cout_transport"]}
c = bl.construire([est], bonnes, S)["reel"]["mb_pct"]["moins"]["lignes"][0]
check("un autre poste estimé n'explique rien", c["cause"] is None, c)

print("Prix à viser")
v = m["moins"]["lignes"][0]["viser"]
check("900 € de coûts à 40 % : 1 500 €, 15 €/mille au lieu de 10", (v["prix"], v["mille"], v["mille_actuel"], v["hausse_pct"]) == (1500, 15, 10, 50), v)
v = bl.prix_a_viser(lente, "cout_horaire", S)
check("450 € de coûts + 3 h × 325 €", v["prix"] == 1425, v)
check("déjà au seuil : rien", bl.prix_a_viser(bonnes[0], "mb_pct", S) is None and m["plus"]["lignes"][0]["viser"] is None)
check("quantité inconnue : la hausse seule", bl.prix_a_viser({**chere, "qte": None}, "mb_pct", S)["mille"] is None)

print("Clients qui reviennent")
ls = [cde(20 + i, matiere=900.0, client="SODEBO") for i in range(3)] + [cde(30, client="SODEBO")] \
    + [cde(31, matiere=900.0, client="MOWI"), cde(32, client="MOWI"), cde(33, matiere=900.0, client="SEUL")]
c = bl.construire(ls, bonnes, S)["reel"]["mb_pct"]["moins"]
check("3 sur 4 revient ; 1 sur 2 et 1 sur 1 non", c["clients"] == [{"client": "SODEBO", "nb": 3, "sur": 4}], c["clients"])
check("cause la plus fréquente", (c["ressort"]["cle"], c["ressort"]["nb"], c["ressort"]["sur"]) == ("cout_matiere", 5, 5), c["ressort"])

print("Commandes retenues et comparaison au devis")
check("provisoire et à vérifier restent dehors, prix estimé dedans",
      [bl.jugee({**chere, **p}) for p in ({"etat": "provisoire"}, {"etat": "a_verifier"}, {"etat": "provisoire", "prix_attendu": True})]
      == [False, False, True])
dv = dict(devis_etat=bl.FIABLE, devis_mb_pct=50.0, devis_prix_vente=1000.0, devis_cout_horaire=500.0, devis_eloigne=None,
          devis_repartition={"couts": {"cout_matiere": 500.0, "cout_transport": 0}, "temps": {"calage": 0.3, "production": 0.7, "arrets": 0}})
cmp = cde(40, pv=950.0, matiere=700.0, h=2.0, calage=0.3, arrets=0.9, **dv)
r = bl.construire([cmp, chere], bonnes, S)["comparaison"]
l = r["mb_pct"]["moins"]["lignes"][0]
check("sans devis fiable : absente", r["mb_pct"]["nb"] == 1, r["mb_pct"])
check("matière : 200 € de plus que prévu", (l["ecart"], l["cause"]["cle"], l["cause"]["ecart"], l["cause"]["unite"]) == (-250, "cout_matiere", 200, "€"), l)
l = r["cout_horaire"]["moins"]["lignes"][0]
check("arrêts : 0,9 h de plus que prévu", (l["ecart"], l["cause"]["cle"], l["cause"]["ecart"], l["cause"]["unite"]) == (-750, "arrets", 0.9, "h"), l)
petit = {**cmp, "repartition": {**cmp["repartition"], "couts": {"cout_matiere": 510.0, "cout_transport": 0}}, "prix_vente": 1000.0}
check("10 € n'expliquent pas 250 €", bl._cause_devis(petit, "mb_pct", -250) is None)
check("une seule commande n'est pas une tendance", r["mb_pct"]["moins"]["ressort"] is None)
check("pas de prix à viser face au devis", l["viser"] is None)
check("période vide", bl.construire([], [], S)["reel"]["mb_pct"]["nb"] == 0)

print()
if FAIL:
    print(f"{len(FAIL)} échec(s) : {FAIL}")
    sys.exit(1)
print("Tous les tests passent.")
