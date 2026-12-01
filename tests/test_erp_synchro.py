"""
Mise à jour du miroir RVGI à la demande (app/services/erp_synchro.py).

Le VPS ne voit pas RVGI : le bouton dépose une demande, le poste SIFA la
relève, l'import du miroir la clôt. Ce test protège le cycle :

1. deux clics rapprochés ne font qu'une demande ;
2. le poste relève la demande une fois, puis plus rien ;
3. la fin de l'import clôt la demande (terminée ou en échec) ;
4. une demande relevée qui n'aboutit pas ne bloque pas les suivantes ;
5. une demande jamais relevée est signalée (poste éteint ?) ;
6. l'estimation : prochain passage du poste, durée médiane des dernières
   synchros (aberrantes écartées, repli sur la config), fin dépassée ;
7. un envoi en échec signalé par le poste clôt la demande tout de suite
   (service et endpoint /api/bridge/erp/demande/echec).

Base temporaire : aucune base réelle n'est lue.
"""
import importlib.util
import sqlite3
import sys
from contextlib import contextmanager
from datetime import datetime, timedelta

sys.path.insert(0, ".")
from app.services import erp_synchro as es  # noqa: E402

ko = 0


def check(libelle, obtenu, attendu):
    global ko
    ok = obtenu == attendu
    if not ok:
        ko += 1
    print(f"  {'OK ' if ok else 'KO '} {libelle}")
    if not ok:
        print(f"       attendu : {attendu!r}\n       obtenu  : {obtenu!r}")


conn = sqlite3.connect(":memory:")
conn.row_factory = sqlite3.Row
spec = importlib.util.spec_from_file_location("mig", "app/core/migrations/2026_11_24_erp_synchro_demandes.py")
mig = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mig)
mig.appliquer(conn)
mig.appliquer(conn)                       # rejouable

print("\nDemande")
r1 = es.demander(conn, "ADV Test")
r2 = es.demander(conn, "Autre")
check("première demande créée", r1["nouvelle"], True)
check("deux clics = une demande", (r2["nouvelle"], r2["demande"]["id"]), (False, r1["demande"]["id"]))

print("\nRelève par le poste")
p1 = es.prendre(conn)
p2 = es.prendre(conn)
check("le poste relève la demande", p1 and p1["id"], r1["demande"]["id"])
check("puis plus rien à relever", p2, None)
etat = es.etat(conn, {"present": True, "importe_le": "2026-11-24 10:00:00"}, {"statut": "en cours"})
check("état : prise", etat["demande"]["statut"], "prise")
check("une demande prise reste la demande ouverte", es.demander(conn, "X")["nouvelle"], False)

print("\nFin de l'import")
check("l'import clôt la demande", es.terminer(conn, True), 1)
check("statut terminée", es.etat(conn, {}, {})["demande"]["statut"], "terminee")
check("un import sans demande ne touche à rien", es.terminer(conn, True), 0)
es.demander(conn, "ADV Test")
es.prendre(conn)
es.terminer(conn, False, "Import partiel")
d = es.etat(conn, {}, {})["demande"]
check("échec avec son message", (d["statut"], d["message"]), ("echec", "Import partiel"))

print("\nPoste muet")
r = es.demander(conn, "ADV Test")
es.prendre(conn)
vieux = es._iso(es.maintenant() - es.DELAI_SANS_REPONSE - timedelta(minutes=1))
conn.execute("UPDATE erp_synchro_demandes SET prise_le=? WHERE id=?", (vieux, r["demande"]["id"]))
check("une demande prise sans réponse est dite en échec", es.etat(conn, {}, {})["demande"]["statut"], "echec")
r3 = es.demander(conn, "ADV Test")
check("et une nouvelle demande peut partir", r3["nouvelle"], True)
ancienne = conn.execute("SELECT statut, message FROM erp_synchro_demandes WHERE id=?", (r["demande"]["id"],)).fetchone()
check("l'abandonnée est close dans l'historique", tuple(ancienne), ("echec", "Sans réponse du poste SIFA"))
vieux = es._iso(es.maintenant() - es.DELAI_NON_RELEVEE - timedelta(minutes=1))
conn.execute("UPDATE erp_synchro_demandes SET demande_le=? WHERE id=?", (vieux, r3["demande"]["id"]))
check("une demande jamais relevée est signalée", bool(es.etat(conn, {}, {})["demande"].get("alerte")), True)

print("\nProchain passage du poste")
check("14:16:24 → 14:18:00", es.prochaine_releve(datetime(2026, 11, 30, 14, 16, 24), 2), datetime(2026, 11, 30, 14, 18))
check("pile sur un passage : ce passage", es.prochaine_releve(datetime(2026, 11, 30, 14, 18, 0), 2), datetime(2026, 11, 30, 14, 18))
check("toutes les 5 min, depuis minuit", es.prochaine_releve(datetime(2026, 11, 30, 9, 1, 0), 5), datetime(2026, 11, 30, 9, 5))
check("passage de minuit", es.prochaine_releve(datetime(2026, 11, 30, 23, 59, 30), 2), datetime(2026, 12, 1, 0, 0))
check("pas par défaut : la config", es.prochaine_releve(datetime(2026, 11, 30, 14, 16, 24)),
      es.prochaine_releve(datetime(2026, 11, 30, 14, 16, 24), es.RVGI_RELEVE_MINUTES))

print("\nDurée d'une synchro")
conn.execute("DELETE FROM erp_synchro_demandes")
conn.commit()
check("sans historique : la durée de la config", es.duree_synchro(conn), timedelta(seconds=es.RVGI_SYNCHRO_DUREE_S))


def finie(prise, secondes, statut="terminee"):
    p = datetime(2026, 11, 30, 10, 0) + timedelta(hours=prise)
    conn.execute("""INSERT INTO erp_synchro_demandes (demande_le, demande_par, statut, prise_le, fin_le)
                    VALUES (?, 'T', ?, ?, ?)""", (es._iso(p), statut, es._iso(p), es._iso(p + timedelta(seconds=secondes))))
    conn.commit()


finie(0, 199)
check("une seule mesure : encore la config", es.duree_synchro(conn), timedelta(seconds=es.RVGI_SYNCHRO_DUREE_S))
for i, sec in enumerate((180, 210, 3, 4000, 190)):        # 3 s et 4 000 s : aberrantes
    finie(i + 1, sec)
check("médiane des dernières, aberrantes écartées", es.duree_synchro(conn), timedelta(seconds=190))
finie(9, 60, statut="echec")
check("une demande en échec ne compte pas", es.duree_synchro(conn), timedelta(seconds=190))

print("\nEstimation affichée")
r = es.demander(conn, "ADV Test")
# Heure de dépôt fixée dans le futur proche : le prochain passage ne dépend
# plus de l'instant où le test tourne (pas de bascule de minute en route).
depot = (es.maintenant() + timedelta(hours=1)).replace(minute=16, second=24)
conn.execute("UPDATE erp_synchro_demandes SET demande_le=? WHERE id=?", (es._iso(depot), r["demande"]["id"]))
d = es.etat(conn, {}, {})["demande"]
prise = depot.replace(minute=18, second=0)
check("en attente : prise en charge au prochain passage", d.get("prise_avant"), es._iso(prise))
check("en attente : données à jour vers passage + durée", d.get("fin_vers"), es._iso(prise + timedelta(seconds=190)))
es.prendre(conn)
d = es.etat(conn, {}, {})["demande"]
check("prise : fin vers relève + durée", d.get("fin_vers"), es._iso(es._lire(d["prise_le"]) + timedelta(seconds=190)))
check("prise : fin pas encore dépassée", d.get("fin_depassee"), False)
conn.execute("UPDATE erp_synchro_demandes SET prise_le=? WHERE id=?",
             (es._iso(es.maintenant() - timedelta(minutes=5)), r["demande"]["id"]))
check("prise depuis 5 min : fin dépassée", es.etat(conn, {}, {})["demande"].get("fin_depassee"), True)
es.terminer(conn, True)
r = es.demander(conn, "ADV Test")
conn.execute("UPDATE erp_synchro_demandes SET demande_le=? WHERE id=?",
             (es._iso(es.maintenant() - es.DELAI_NON_RELEVEE - timedelta(minutes=1)), r["demande"]["id"]))
d = es.etat(conn, {}, {})["demande"]
check("poste muet : alerte, et aucune estimation", (bool(d.get("alerte")), d.get("prise_avant"), d.get("fin_vers")),
      (True, None, None))

print("\nEnvoi en échec signalé par le poste")
check("demande en attente : rien à clore", es.signaler_echec(conn, "x"), 0)
es.prendre(conn)
check("la demande relevée passe en échec", es.signaler_echec(conn, "La connexion   sous-jacente a été fermée"), 1)
d = es.etat(conn, {}, {})["demande"]
check("avec la raison, espaces normalisés", (d["statut"], d["message"]),
      ("echec", "Envoi impossible depuis le poste SIFA (La connexion sous-jacente a été fermée)"))
check("une nouvelle demande peut partir aussitôt", es.demander(conn, "ADV Test")["nouvelle"], True)

import database  # noqa: E402,F401  (shim d'abord, cf. CLAUDE.md)
from app.routers import api_bridge  # noqa: E402

portees = []


@contextmanager
def _db():
    yield conn


api_bridge._require_scope = lambda cle, portee: portees.append((cle, portee))
api_bridge.get_db = _db
es.prendre(conn)
rep = api_bridge.erp_echec_demande(api_bridge.EchecDemandeIn(detail="Délai dépassé"), x_api_key="cle-test")
check("endpoint : clé exigée en portée erp:write", portees, [("cle-test", "erp:write")])
check("endpoint : la demande est close", rep, {"closes": 1})
check("endpoint : message", es.etat(conn, {}, {})["demande"]["message"], "Envoi impossible depuis le poste SIFA (Délai dépassé)")

print()
if ko:
    print(f"test_erp_synchro : {ko} échec(s)")
    sys.exit(1)
print("test_erp_synchro : OK")
