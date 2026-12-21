"""
Journal automatique de marche : ce que la machine a fait, sans rien saisir.

Objectif d'Eugène (17/12/2026) : les passages arrêt / production et le
métrage viennent de la machine ; le conducteur ne donne plus que le
qualitatif — la cause et le contexte d'un arrêt, son dossier, son arrivée et
son départ. En attendant que ce soit solide, tout reste « dans notre coin » :
le journal vit dans la base des données machine, la saisie de production
n'est ni écrite ni modifiée. Elle est seulement lue, pour le dossier et le
conducteur en vigueur, et pour reprendre la cause qu'un conducteur a saisie
lui-même (sa saisie qualifie l'arrêt, comme elle le requalifiera quand le
journal écrira dans la saisie).

Segments, d'après la vitesse (aucun code n'est nécessaire : vitesse à 0 =
arrêt) :
- production : la machine tourne ; les micro-arrêts (plus courts que
  `arret_duree_min_s`) y sont comptés à part, sans ligne à eux ;
- arrêt : vitesse sous `arret_vitesse_max` au moins `arret_duree_min_s` ;
- calage : au début du passage d'un nouveau dossier (« 01 Démarrer un
  dossier » ou une opération de calage, sur un autre dossier que celui qui
  tournait, ou sur le même après sa clôture), jusqu'à la première saisie de
  production ; sans elle, jusqu'à la première marche stable
  (`marche_stable_s` sans interruption). Reprendre le dossier qui tournait
  (relève, lendemain) n'est pas un calage ; un changement de contre-partie
  en cours de dossier non plus : ses arrêts restent des arrêts ;
- sans données : le collecteur ne lisait pas l'automate.

Passages d'un dossier : il court de « Démarrer un dossier » (ou d'un dossier
déclaré) à « Fin de production », à un départ du personnel ou à un autre
dossier. « Fin de production » avec fin_dossier = 1 (ou « Dossier terminé »
déclaré) le clôture ; sinon il reprend au passage suivant (relève, lendemain).

Vitesses (choix d'Eugène) :
- vitesse en marche : mètres produits ÷ temps où la machine tourne ;
- vitesse effective : celle du dossier, mètres produits ÷ temps de
  production et d'arrêts de ses passages, additionnés. Le calage n'y entre
  pas (précision d'Eugène le 17/12), ni le changement de dossier, ni la
  nuit entre deux passages, ni les périodes sans données : on ne sait pas
  ce qu'a fait la machine.

Étude : docs/donnees-machine-opcua.md.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timedelta

from app.services import machine_signaux as ms
from config import (
    MACHINE_CATEGORIES_ARRET,
    MACHINE_CATEGORIES_CALAGE,
    MACHINE_CATEGORIES_MARCHE,
    MACHINE_CATEGORIES_PERSONNEL,
    MACHINE_CODE_ARRET_A_PRECISER,
    MACHINE_CODE_ARRIVEE,
    MACHINE_CODE_DEBUT_DOSSIER,
    MACHINE_CODE_DEPART,
    MACHINE_CODE_FIN_PRODUCTION,
    MACHINE_MARCHE_OUBLI_S,
    MACHINE_FIN_CALAGE_STABLE_S,
    MACHINE_TROU_S,
)

# Sans aucune saisie ni déclaration pendant ce temps, plus personne n'est en
# poste et le passage du dossier s'arrête (départ oublié).
DECLARATION_MAX_H = 14
# Une déclaration se fait à l'heure qu'il est, ou à une heure passée de moins de :
DECLARATION_RECUL_H = 12
TYPES_DECLARATION = ("arrivee", "depart", "dossier", "fin")
TEXTE_MAX = 120
# Un état qui ne dure pas plus que ça est un rebond de saisie, pas un
# changement : la relève saisit 89, 87, 86 et 01 en quelques secondes.
REBOND_S = 60
# Recherche des passages d'un dossier.
DOSSIER_RECUL_JOURS = 14
COMMENTAIRE_MAX = 500


# ─── Lectures ────────────────────────────────────────────────────────

def _source(conn, source_id):
    r = conn.execute(
        "SELECT s.id, s.arret_duree_min_s, s.marche_stable_s, s.saisie_arret_min_s, m.nom AS machine "
        "FROM machine_sources s JOIN machines m ON m.id = s.machine_id WHERE s.id = ?",
        (source_id,)).fetchone()
    if not r:
        raise LookupError(f"Source {source_id} inconnue.")
    return r


def _variable(conn, source_id, role, unite=None):
    sql = "SELECT id FROM machine_variables WHERE source_id = ? AND role = ?"
    args = [source_id, role]
    if unite is not None:
        sql += " AND lower(COALESCE(unite, '')) = ?"
        args.append(unite)
    r = conn.execute(sql + " ORDER BY ordre, id LIMIT 1", args).fetchone()
    return r["id"] if r else None


def _ms(dt):
    """datetime naïve heure de Paris → ms UTC."""
    return int(dt.replace(tzinfo=ms._tz()).timestamp() * 1000)


def _heure(t):
    return ms._ms_local(t).strftime("%H:%M:%S")


def _muet_depuis(source_id, maintenant_ms):
    with ms.historique_db() as h:
        r = h.execute("SELECT etat FROM detection WHERE source_id = ?", (source_id,)).fetchone()
    etat = json.loads(r["etat"]) if r else {}
    if etat.get("marqueurs") and etat.get("dernier_vu") is not None \
            and maintenant_ms - etat["dernier_vu"] > MACHINE_TROU_S * 1000:
        return etat["dernier_vu"]
    return None


def _declarations(source_id, debut_ms, fin_ms):
    with ms.historique_db() as h:
        return [dict(r) for r in h.execute(
            "SELECT id, type, ts_ms, conducteur, no_dossier, par, le FROM declarations "
            "WHERE source_id = ? AND ts_ms >= ? AND ts_ms < ? ORDER BY ts_ms, id",
            (source_id, debut_ms, fin_ms))]


def _etat_vide():
    return {"dossier": "", "actif": False, "clos": False, "conducteur": "", "operation": "",
            "dossier_origine": None, "conducteur_origine": None, "conducteur_ms": None}


class Contexte:
    """Dossier et conducteur dans le temps, d'après les saisies de production
    et les déclarations faites dans la vue : la plus récente l'emporte.

    `actif` : un passage du dossier est en cours (de « Démarrer un dossier » ou
    d'un dossier déclaré, jusqu'à « Fin de production », un départ ou un
    dossier terminé). Une arrivée reprend le dernier dossier s'il n'est pas
    clôturé. Sans rien pendant DECLARATION_MAX_H, le passage s'arrête et plus
    personne n'est en poste.

    Les segments ne voient que les états qui durent plus de REBOND_S : la
    relève (89, 87, 86 puis 01 du même dossier en quelques secondes) ne fait
    qu'un changement de conducteur.

    `debuts_calage` : instants où commence le passage d'un AUTRE dossier (ou
    du même après sa clôture). Reprendre le dossier qui tournait — relève,
    lendemain matin — n'est pas un calage, même par « Démarrer un dossier »."""

    LIMITE_MS = DECLARATION_MAX_H * 3_600_000

    def __init__(self, saisies, declarations):
        evs = [(_ms(s["quand"]), 0, "saisie", s) for s in saisies]
        evs += [(d["ts_ms"], 1, "declaration", d) for d in declarations]
        self.evs = sorted(evs, key=lambda e: (e[0], e[1]))
        self.changements = []            # [(ts, état valable à partir de ts)]
        self.debuts_calage = []
        e = _etat_vide()
        dernier = None
        dossier_tournant, clos_tournant = "", False
        for ts, _, genre, x in self.evs:
            if dernier is not None and (e["actif"] or e["conducteur"]) and ts - dernier > self.LIMITE_MS:
                e = dict(e, actif=False, conducteur="", conducteur_origine=None)
                self.changements.append((dernier + self.LIMITE_MS, e))
            e = dict(e)
            self._appliquer(e, ts, genre, x)
            self.changements.append((ts, e))
            ouvre = (x["code"] == MACHINE_CODE_DEBUT_DOSSIER or x["categorie"] in MACHINE_CATEGORIES_CALAGE) \
                if genre == "saisie" else x["type"] == "dossier"
            if ouvre and e["actif"] and e["dossier"] and (e["dossier"] != dossier_tournant or clos_tournant):
                self.debuts_calage.append(ts)
            if e["dossier"]:
                dossier_tournant, clos_tournant = e["dossier"], e["clos"]
            dernier = ts
        if dernier is not None and (e["actif"] or e["conducteur"]):
            self.changements.append((dernier + self.LIMITE_MS,
                                     dict(e, actif=False, conducteur="", conducteur_origine=None)))
        # États durables : un changement suivi d'un autre en moins de
        # REBOND_S est sauté.
        sig, avant = [], self._cle(_etat_vide())
        for ts, x in self.changements:
            if self._cle(x) != avant:
                sig.append((ts, x))
                avant = self._cle(x)
        garde = [c for i, c in enumerate(sig)
                 if i == len(sig) - 1 or sig[i + 1][0] - c[0] >= REBOND_S * 1000]
        self.stables, avant = [], self._cle(_etat_vide())
        for ts, x in garde:
            if self._cle(x) != avant:
                self.stables.append((ts, x))
                avant = self._cle(x)

    @staticmethod
    def _appliquer(e, ts, genre, x):
        def conducteur(nom, origine):
            e.update(conducteur=nom, conducteur_origine=origine if nom else None, conducteur_ms=ts if nom else None)

        def dossier(no, origine):
            if no != e["dossier"]:
                e.update(dossier=no, clos=False)
            e.update(dossier_origine=origine, actif=True, clos=False)

        def reprendre():
            if e["dossier"] and not e["clos"]:
                e["actif"] = True

        if genre == "saisie":
            code = x["code"]
            e["operation"] = x["operation"]
            if code == MACHINE_CODE_ARRIVEE:
                if x["operateur"]:
                    conducteur(x["operateur"], "saisie")
                reprendre()
            elif code == MACHINE_CODE_DEPART:
                conducteur("", None)
                e["actif"] = False
            elif code == MACHINE_CODE_FIN_PRODUCTION:
                if x["no_dossier"] and x["no_dossier"] != e["dossier"]:
                    e.update(dossier=x["no_dossier"], dossier_origine="saisie")
                e["actif"] = False
                if x.get("fin_dossier"):
                    e["clos"] = True
            else:
                if x["operateur"]:
                    conducteur(x["operateur"], "saisie")
                if x["no_dossier"]:
                    dossier(x["no_dossier"], "saisie")
                else:
                    reprendre()
        elif x["type"] == "arrivee":
            conducteur(x["conducteur"], "declaration")
            reprendre()
        elif x["type"] == "depart":
            conducteur("", None)
            e["actif"] = False
        elif x["type"] == "dossier":
            dossier(x["no_dossier"], "declaration")
        elif x["type"] == "fin":
            e.update(actif=False, clos=True)

    @staticmethod
    def _cle(e):
        return (e["dossier"], e["actif"], e["clos"], e["conducteur"])

    def bascules(self, debut_ms, fin_ms):
        """Instants de [debut, fin] où le dossier, son passage ou le conducteur
        changent durablement (une saisie qui ne change rien, ou un rebond, ne
        coupe pas un segment)."""
        return [ts for ts, _ in self.stables if debut_ms < ts < fin_ms]

    def stable(self, t_ms):
        """État durable à t (celui qui sert aux segments)."""
        r = _etat_vide()
        for ts, e in self.stables:
            if ts > t_ms:
                break
            r = e
        return dict(r)

    def a(self, t_ms):
        r = _etat_vide()
        for ts, e in self.changements:
            if ts > t_ms:
                break
            r = e
        return dict(r)

    def morceaux(self, debut_ms, fin_ms):
        """[{debut, fin, etat, clos_fin}] couvrant [debut, fin] ; `clos_fin` :
        le passage s'achève par la clôture de son dossier."""
        bornes = [debut_ms] + self.bascules(debut_ms, fin_ms) + [fin_ms]
        sortie = []
        for i in range(len(bornes) - 1):
            if bornes[i + 1] <= bornes[i]:
                continue
            etat = self.stable(bornes[i])
            apres = self.stable(bornes[i + 1]) if i + 1 < len(bornes) - 1 or bornes[i + 1] < fin_ms else None
            sortie.append({"debut": bornes[i], "fin": bornes[i + 1], "etat": etat,
                           "clos_fin": bool(apres and etat["actif"] and apres["clos"]
                                            and apres["dossier"] == etat["dossier"])})
        return sortie


def _contexte(conn, src, source_id, debut_ms, fin_ms):
    """Contexte et saisies utiles à [debut, fin] (14 h d'historique avant)."""
    avant = debut_ms - Contexte.LIMITE_MS - 3_600_000
    saisies = ms._saisies_machine(conn, src["machine"], ms._ms_local(avant),
                                  ms._ms_local(fin_ms) + timedelta(minutes=ms.MACHINE_RAPPROCHEMENT_MARGE_MIN))
    decls = _declarations(source_id, avant, fin_ms + 1)
    return Contexte(saisies, decls), saisies, decls


def codes_arret(conn):
    """Codes proposés pour qualifier un arrêt : catégories d'arrêt, puis calage."""
    from app.services.operations_config import load_operations_dict
    ordre = {c: i for i, c in enumerate(MACHINE_CATEGORIES_ARRET + MACHINE_CATEGORIES_CALAGE)}
    sortie = [{"code": c, "libelle": o.get("label") or "", "categorie": o.get("category")}
              for c, o in load_operations_dict(conn).items()
              if o.get("category") in ordre and c != MACHINE_CODE_ARRET_A_PRECISER]
    sortie.sort(key=lambda o: (ordre[o["categorie"]], o["code"]))
    return sortie


def premiere_marche_stable(interruptions, depuis_ms, jusqua_ms, stable_s, avance=None):
    """Début de la première période sans interruption d'au moins `stable_s`
    après `depuis_ms`, ou None. `interruptions` : [(debut, fin)] triées.
    `avance(debut, fin)` : la marche produit-elle ? Un essai où la vitesse
    n'est pas nulle mais où le compteur ne bouge pas n'est pas une marche
    stable."""
    def stable(t0, t1):
        return t1 - t0 >= stable_s * 1000 and (avance is None or avance(t0, t1))

    t = depuis_ms
    for debut, fin in interruptions:
        if fin <= t:
            continue
        if debut > t and stable(t, debut):
            return t
        t = max(t, fin)
    if stable(t, jusqua_ms):
        return t
    return None


def marche_stable_apres(interruptions, depuis_ms, entree_ms, jusqua_ms, stable_s, avance=None):
    """Fin d'un calage : première marche stable qui contient la saisie de
    production du conducteur ou qui la suit. Sans saisie (`entree_ms` None),
    première marche stable après `depuis_ms`."""
    if entree_ms is None or entree_ms >= jusqua_ms:
        return premiere_marche_stable(interruptions, depuis_ms, jusqua_ms, stable_s, avance)
    if any(d <= entree_ms < f for d, f in interruptions):
        depart = entree_ms            # à l'arrêt à la saisie : la marche qui suit
    else:                             # en marche : elle compte depuis son début
        depart = max([depuis_ms] + [f for d, f in interruptions if f <= entree_ms])
    return premiere_marche_stable(interruptions, max(depuis_ms, depart), jusqua_ms, stable_s, avance)


def _avance(b0, compteur_id):
    """`avance(t0, t1)` : le compteur de mètres a-t-il bougé entre t0 et t1 ?
    Sans compteur ou sans valeur, on ne sait pas : oui."""
    def avance(t0, t1):
        if compteur_id is None:
            return True
        v = [b0.execute("SELECT valeur FROM signaux WHERE variable_id = ? AND ts_ms <= ? "
                        "ORDER BY ts_ms DESC LIMIT 1", (compteur_id, t)).fetchone() for t in (t0, t1)]
        if not v[0] or not v[1]:
            return True
        x0, x1 = ms._num(v[0]["valeur"]), ms._num(v[1]["valeur"])
        return x0 is None or x1 is None or x1 > x0
    return avance


def fin_calage_machine(conn, machine_nom, depuis, jusqua):
    """Fin de calage lue sur la machine, pour la proposer à la clôture :
    début de la première marche de MACHINE_FIN_CALAGE_STABLE_S sans
    interruption, compteur qui avance, après `depuis` (datetimes naïves,
    heure de Paris). None sans source active, sans données ou sans marche
    assez longue. Rien n'est écrit : le conducteur choisit l'heure."""
    if not machine_nom or depuis is None or jusqua is None or jusqua <= depuis:
        return None
    src = conn.execute(
        "SELECT s.id FROM machine_sources s JOIN machines m ON m.id = s.machine_id "
        "WHERE trim(m.nom) = trim(?) AND s.actif = 1 ORDER BY s.id LIMIT 1", (machine_nom,)).fetchone()
    if not src:
        return None
    source_id = src["id"]
    vitesse_id = _variable(conn, source_id, "vitesse")
    if vitesse_id is None:
        return None
    a, z = _ms(depuis), _ms(jusqua)
    with ms.bruts_db() as b:
        r = b.execute("SELECT MIN(ts_ms) FROM signaux WHERE variable_id = ?", (vitesse_id,)).fetchone()
    # Les données doivent couvrir le début du calage : sinon la première
    # marche vue n'est peut-être pas la première.
    if not r or r[0] is None or r[0] > a:
        return None
    seuil = int(conn.execute("SELECT arret_duree_min_s FROM machine_sources WHERE id = ?",
                             (source_id,)).fetchone()[0]) * 1000
    muet = _muet_depuis(source_id, z)
    with ms.historique_db() as h:
        evs = [dict(e) for e in h.execute(
            "SELECT type, debut_ms, fin_ms FROM evenements WHERE source_id = ? AND type IN ('arret', 'trou') "
            "AND debut_ms < ? AND (fin_ms IS NULL OR fin_ms > ?) ORDER BY debut_ms", (source_id, z, a))]
    interruptions = [(e["debut_ms"], e["fin_ms"] if e["fin_ms"] is not None else z) for e in evs
                     if e["type"] == "trou" or e["fin_ms"] is None or e["fin_ms"] - e["debut_ms"] >= seuil]
    if muet is not None and muet < z:
        interruptions.append((muet, z))
    interruptions.sort()
    with ms.bruts_db() as b0:
        t = premiere_marche_stable(interruptions, a, z, MACHINE_FIN_CALAGE_STABLE_S,
                                   _avance(b0, _variable(conn, source_id, "compteur", "m")))
    return ms._ms_local(t) if t is not None else None


# ─── Segments ────────────────────────────────────────────────────────

def segments(conn, source_id, debut_ms, fin_ms, maintenant_ms=None):
    """Segments production / arrêt / calage / sans données de [debut, fin],
    tronqués à maintenant et au début des données de la source."""
    src = _source(conn, source_id)
    maintenant_ms = maintenant_ms if maintenant_ms is not None else int(time.time() * 1000)
    duree_min_ms = int(src["arret_duree_min_s"]) * 1000
    vitesse_id = _variable(conn, source_id, "vitesse")
    if vitesse_id is None:
        return []
    with ms.bruts_db() as b:
        r = b.execute("SELECT MIN(ts_ms) FROM signaux WHERE variable_id = ?", (vitesse_id,)).fetchone()
    premiere = r[0] if r else None
    if premiere is None:
        return []
    a = max(debut_ms, premiere)
    z = min(fin_ms, maintenant_ms)
    if a >= z:
        return []
    muet = _muet_depuis(source_id, maintenant_ms)

    with ms.historique_db() as h:
        evs = [dict(r) for r in h.execute(
            "SELECT id, type, debut_ms, fin_ms, debut_connu, fin_connue FROM evenements "
            "WHERE source_id = ? AND type IN ('arret', 'trou') AND debut_ms < ? "
            "AND (fin_ms IS NULL OR fin_ms > ?) ORDER BY debut_ms", (source_id, z, a))]
        qualifs = {r["evenement_id"]: dict(r) for r in h.execute(
            "SELECT evenement_id, code, libelle, commentaire, par, le FROM qualifications "
            "WHERE evenement_id IN (SELECT id FROM evenements WHERE source_id = ? "
            "AND debut_ms < ? AND (fin_ms IS NULL OR fin_ms > ?))", (source_id, z, a))}
    grands, micros = [], []
    for e in evs:
        ouvert = e["fin_ms"] is None
        f = e["fin_ms"]
        if ouvert:
            f = muet if muet is not None and muet > e["debut_ms"] else maintenant_ms
        item = {**e, "f": f, "ouvert": ouvert}
        if e["type"] == "arret" and not ouvert and e["fin_ms"] - e["debut_ms"] < duree_min_ms:
            micros.append(item)
        else:
            grands.append(item)
    if muet is not None and muet < z:
        grands.append({"id": None, "type": "trou", "debut_ms": muet, "f": z, "ouvert": True,
                       "debut_connu": 1, "fin_connue": 1})
    grands.sort(key=lambda e: e["debut_ms"])

    # Découpage brut : production entre les arrêts et trous.
    segs = []
    t = a
    for e in grands:
        if e["f"] <= t:
            continue
        if e["debut_ms"] > t:
            segs.append({"type": "production", "debut_ms": t, "fin_ms": e["debut_ms"], "ouvert": False})
        segs.append({"type": "arret" if e["type"] == "arret" else "trou",
                     "debut_ms": max(e["debut_ms"], a), "fin_ms": min(e["f"], z),
                     "ouvert": e["ouvert"] and e["f"] >= z, "evenement_id": e["id"],
                     "debut_connu": bool(e["debut_connu"]) and e["debut_ms"] >= a,
                     "fin_connue": bool(e.get("fin_connue", 1)) and not (e["ouvert"] and muet is not None)})
        t = max(t, e["f"])
    if t < z:
        segs.append({"type": "production", "debut_ms": t, "fin_ms": z, "ouvert": z >= maintenant_ms})

    # Saisies : dossier et conducteur en vigueur, cause saisie, débuts de calage.
    contexte, saisies, decls = _contexte(conn, src, source_id, a, z)
    interruptions = [(e["debut_ms"], e["f"]) for e in grands]
    compteur_id = _variable(conn, source_id, "compteur", "m")
    # Calage : du début du passage d'un nouveau dossier jusqu'à la première
    # marche stable — `marche_stable_s` sans interruption, compteur qui
    # avance. Tant que la machine ne tient pas, c'est du calage : essais de
    # marche et arrêts compris, même après une saisie de production.
    with ms.bruts_db() as b0:
        avance = _avance(b0, compteur_id)

        debuts = sorted(set(contexte.debuts_calage))
        productions = sorted(_ms(x["quand"]) for x in saisies if x["categorie"] in MACHINE_CATEGORIES_MARCHE)
        fenetres = []
        for i, t0 in enumerate(debuts):
            if t0 >= z:
                continue
            suivant = debuts[i + 1] if i + 1 < len(debuts) else None
            entree = next((p for p in productions if p >= t0 and (suivant is None or p < suivant)), None)
            stable = marche_stable_apres(interruptions, t0, entree, z, int(src["marche_stable_s"]), avance)
            fin_cal = stable if stable is not None else z
            if suivant is not None:
                fin_cal = min(fin_cal, suivant)
            if fin_cal > a:
                fenetres.append((t0, fin_cal))

    # Coupe aux débuts de calage et aux changements de contexte (un segment
    # porte un seul passage de dossier, un seul conducteur), puis type calage
    # sur ce qui tombe dedans.
    coupes = sorted({c for f in fenetres for c in f if a < c < z}
                    | set(contexte.bascules(a, z)))
    morceaux = []
    for sg in segs:
        bornes = [sg["debut_ms"]] + [c for c in coupes if sg["debut_ms"] < c < sg["fin_ms"]] + [sg["fin_ms"]]
        for i in range(len(bornes) - 1):
            m = dict(sg)
            m["debut_ms"], m["fin_ms"] = bornes[i], bornes[i + 1]
            if i > 0:
                m["debut_connu"] = True
            if i < len(bornes) - 2:
                m["fin_connue"] = True
                m["ouvert"] = False
            morceaux.append(m)
    for m in morceaux:
        if m["type"] != "trou" and contexte.stable(m["debut_ms"])["actif"] \
                and any(f0 <= m["debut_ms"] and m["fin_ms"] <= f1 for f0, f1 in fenetres):
            m["calage_dossier"] = True

    with ms.bruts_db() as b:
        def compteur(t):
            if compteur_id is None:
                return None
            r = b.execute("SELECT valeur FROM signaux WHERE variable_id = ? AND ts_ms <= ? "
                          "ORDER BY ts_ms DESC LIMIT 1", (compteur_id, t)).fetchone()
            return ms._num(r["valeur"]) if r else None

        valeurs = {}
        for m in morceaux:
            for t in (m["debut_ms"], m["fin_ms"]):
                if t not in valeurs:
                    valeurs[t] = compteur(t)

    # Arrivée, départ, démarrer un dossier, fin de production : jamais la
    # cause d'un arrêt.
    # « Arrêt à préciser », écrit seul par la machine : pas une cause.
    causes = [x for x in saisies if x["categorie"] not in MACHINE_CATEGORIES_PERSONNEL
              and x["code"] != MACHINE_CODE_ARRET_A_PRECISER]
    sortie = []
    for m in morceaux:
        d, f = m["debut_ms"], m["fin_ms"]
        duree_s = max(0, int(round((f - d) / 1000)))
        if duree_s == 0:
            continue
        v0, v1 = valeurs.get(d), valeurs.get(f)
        metres = round(v1 - v0) if v0 is not None and v1 is not None and v1 >= v0 else None
        ctx = contexte.stable(d)
        seg = {
            "type": m["type"], "debut_ms": d, "fin_ms": f, "duree_s": duree_s,
            "debut": _heure(d), "fin": None if m["ouvert"] else _heure(f),
            "en_cours": m["ouvert"], "debut_connu": m.get("debut_connu", True),
            "fin_connue": m.get("fin_connue", True),
            "metres": metres,
            "dossier": ctx["dossier"] if ctx["actif"] else "",
            "conducteur": ctx["conducteur"],
            "evenement_id": m.get("evenement_id"),
        }
        if m["type"] == "production":
            mic = [(max(x["debut_ms"], d), min(x["f"], f)) for x in micros
                   if x["debut_ms"] < f and x["f"] > d]
            micro_s = sum(max(0, y - x) for x, y in mic) / 1000
            seg["micro"] = {"nb": len(mic), "duree_s": int(round(micro_s))}
            marche = duree_s - micro_s
            seg["vitesse"] = round(metres / (marche / 60)) if metres is not None and marche >= 60 else None
        if m["type"] == "arret":
            justif, _ = ms.rapprocher(causes, ms._ms_local(d), ms._ms_local(f))
            q = qualifs.get(m.get("evenement_id"))
            if q:
                seg["cause"] = {"code": q["code"], "libelle": q["libelle"], "commentaire": q["commentaire"] or "",
                                "origine": "qualifie", "par": q["par"], "le": q["le"]}
            elif justif:
                seg["cause"] = {"code": justif["code"], "libelle": justif["operation"], "commentaire": "",
                                "origine": "saisie", "par": justif["operateur"],
                                "le": justif["quand"].strftime("%H:%M")}
                seg["_cause_ms"] = _ms(justif["quand"])
            else:
                seg["cause"] = None
            # Un arrêt expliqué par un code de calage (changement de
            # contre-partie…) hors du calage de début de dossier reste un
            # arrêt : le dossier produisait.
            if m.get("calage_dossier"):
                seg["type"] = "calage"
        elif m.get("calage_dossier"):
            seg["type"] = "calage"
        # Entre la clôture d'un dossier et le suivant, le conducteur en
        # poste : changement de dossier, pas un arrêt sans dossier.
        if seg["type"] != "trou" and not ctx["actif"] and ctx["clos"] and ctx["conducteur"]:
            seg["type"] = "changement"
        # Personne en poste, aucun passage de dossier : la machine est à
        # l'arrêt hors poste (nuit, week-end), pas en panne.
        elif seg["type"] == "arret" and not ctx["actif"] and not ctx["conducteur"]:
            seg["type"] = "hors_poste"
            seg["cause"] = None
        sortie.append(seg)
    sortie = _blocs_arret(sortie, productions, int(src["marche_stable_s"]))
    sortie = _regrouper(sortie, saisies, decls)
    # Seuls les arrêts longs sont à saisir : les courts restent visibles et
    # comptés, sans être réclamés au conducteur.
    seuil = int(src["saisie_arret_min_s"])
    for seg in sortie:
        seg["a_qualifier"] = seg["type"] == "arret" and not seg.get("cause") and seg["duree_s"] >= seuil
    return sortie


def _essai(seg):
    """Marche où le compteur n'avance pas : un essai, pas de la production."""
    return seg["type"] == "production" and seg["metres"] == 0


def _blocs_arret(segs, productions, stable_s):
    """Un arrêt et ce qui le prolonge font une seule ligne.

    - Arrêt expliqué (saisie du conducteur ou qualification) : il dure jusqu'à
      la marche stable qui contient sa saisie de production suivante, essais
      de marche et arrêts compris (61 Nettoyage de 06:41 à 07:29 = une ligne,
      pas neuf arrêts). Une marche de MACHINE_MARCHE_OUBLI_S avant cette
      saisie y met fin quand même : la reprise a été saisie en retard.
    - Arrêt sans cause : il absorbe les marches à 0 m suivies d'un autre
      arrêt (deux arrêts séparés par 19 s de marche sans avance = un seul)."""
    sortie, i = [], 0
    while i < len(segs):
        s = segs[i]
        if s["type"] != "arret":
            sortie.append(s)
            i += 1
            continue
        explique = s.get("cause") is not None
        t_ref = s.get("_cause_ms") or s["debut_ms"]
        entree = next((p for p in productions if p >= t_ref - 60_000), None) if explique else None
        j = i + 1
        while j < len(segs):
            n = segs[j]
            if n["dossier"] != s["dossier"] or n["conducteur"] != s["conducteur"]:
                break
            if n["type"] == "arret":
                j += 1
                continue
            if n["type"] != "production":
                break
            if _essai(n):
                suite = segs[j + 1] if j + 1 < len(segs) else None
                if explique or (suite and suite["type"] == "arret"):
                    j += 1
                    continue
                break
            if not explique:
                break
            stable = n["duree_s"] >= stable_s and (n["metres"] or 0) > 0
            if entree is None or n["fin_ms"] > entree:
                if stable:
                    break
                j += 1
                continue
            if n["duree_s"] >= MACHINE_MARCHE_OUBLI_S:
                break
            j += 1
        bloc = segs[i:j]
        sortie.append(_fusion(bloc) if len(bloc) > 1 else s)
        i = j
    for s in sortie:
        s.pop("_cause_ms", None)
    return sortie


def _fusion(bloc):
    """Une ligne pour plusieurs segments contigus (arrêts et essais)."""
    p = dict(bloc[0])
    arrets = [x for x in bloc if x["type"] == "arret"]
    marches = [x for x in bloc if x["type"] == "production"]
    p.update(fin_ms=bloc[-1]["fin_ms"], fin=bloc[-1]["fin"], en_cours=bloc[-1]["en_cours"],
             fin_connue=bloc[-1]["fin_connue"], duree_s=sum(x["duree_s"] for x in bloc),
             metres=None if any(x["metres"] is None for x in bloc) else sum(x["metres"] for x in bloc),
             micro=None, vitesse=None,
             essais={"nb": len(marches), "marche_s": sum(x["duree_s"] for x in marches)},
             evenements=[x["evenement_id"] for x in arrets if x.get("evenement_id")])
    causes = [x["cause"] for x in arrets if x.get("cause")]
    p["cause"] = next((c for c in causes if c["origine"] == "qualifie"), causes[0] if causes else None)
    return p


def _regrouper(segs, saisies, decls):
    """Un calage (ou un changement de dossier) d'un seul tenant fait une seule
    ligne : ses essais de marche et ses arrêts en sont le détail."""
    sortie = []
    for seg in segs:
        p = sortie[-1] if sortie else None
        groupe = seg["type"] in ("calage", "changement", "hors_poste")
        if groupe:
            essai = {"nb": 1 if seg.get("micro") is not None else 0,
                     "marche_s": seg["duree_s"] if seg.get("micro") is not None else 0}
            seg = dict(seg, essais=essai, evenement_id=None, micro=None, vitesse=None)
        if groupe and p and p["type"] == seg["type"] and p["fin_ms"] == seg["debut_ms"] \
                and p["dossier"] == seg["dossier"] and p["conducteur"] == seg["conducteur"]:
            p.update(fin_ms=seg["fin_ms"], fin=seg["fin"], en_cours=seg["en_cours"],
                     fin_connue=seg["fin_connue"], duree_s=p["duree_s"] + seg["duree_s"])
            p["metres"] = None if p["metres"] is None or seg["metres"] is None else p["metres"] + seg["metres"]
            p["essais"] = {"nb": p["essais"]["nb"] + seg["essais"]["nb"],
                           "marche_s": p["essais"]["marche_s"] + seg["essais"]["marche_s"]}
            p["cause"] = p.get("cause") or seg.get("cause")
            continue
        sortie.append(seg)
    # Cause d'un calage : la saisie ou la déclaration qui l'a ouvert.
    for seg in sortie:
        if seg["type"] != "calage":
            continue
        ouvre = [x for x in saisies if _ms(x["quand"]) <= seg["debut_ms"] and x.get("no_dossier") == seg["dossier"]]
        if ouvre:
            x = ouvre[-1]
            seg["cause"] = {"code": x["code"], "libelle": x["operation"], "commentaire": "",
                            "origine": "saisie", "par": x["operateur"], "le": x["quand"].strftime("%H:%M")}
    return sortie


def totaux(segs):
    prod = arret = calage = trou = micro = changement = hors_poste = 0.0
    metres_prod = 0
    metres_connus = True
    nb_arrets = a_qualifier = 0
    for s in segs:
        d = s["duree_s"]
        if s["type"] == "production":
            prod += d
            micro += s["micro"]["duree_s"]
            if s["metres"] is None:
                metres_connus = False
            else:
                metres_prod += s["metres"]
        elif s["type"] == "arret":
            arret += d
            nb_arrets += 1
            if s.get("a_qualifier"):
                a_qualifier += 1
        elif s["type"] == "calage":
            calage += d
        elif s["type"] == "changement":
            changement += d
        elif s["type"] == "hors_poste":
            hors_poste += d
        else:
            trou += d
    marche = prod - micro
    metres = metres_prod if metres_connus else None
    return {
        "production_s": int(prod), "marche_s": int(marche), "micro_s": int(micro),
        "arret_s": int(arret + micro), "arrets_nb": nb_arrets, "a_qualifier": a_qualifier,
        "calage_s": int(calage), "changement_s": int(changement), "hors_poste_s": int(hors_poste),
        "sans_donnees_s": int(trou),
        "metres": metres,
        "vitesse_en_marche": round(metres / (marche / 60)) if metres is not None and marche >= 60 else None,
        # Effective : arrêts compris, calage et changement de dossier non.
        "vitesse_effective": round(metres / ((prod + arret) / 60))
        if metres is not None and prod + arret >= 60 else None,
    }


def bilan_dossier(conn, source_id, no_dossier, ancre_ms, maintenant_ms=None):
    """Bilan d'un dossier sur tous ses passages : ceux qui entourent `ancre_ms`
    et ne sont séparés par aucune clôture du dossier (14 jours en arrière au
    plus). Vitesse effective = mètres ÷ temps de production et d'arrêts de ces
    passages, calage exclu."""
    src = _source(conn, source_id)
    maintenant_ms = maintenant_ms if maintenant_ms is not None else int(time.time() * 1000)
    debut = ancre_ms - DOSSIER_RECUL_JOURS * 86_400_000
    ctx, _, _ = _contexte(conn, src, source_id, debut, maintenant_ms)
    siens = [m for m in ctx.morceaux(debut, maintenant_ms)
             if m["etat"]["actif"] and m["etat"]["dossier"] == no_dossier]
    # Morceaux contigus = un même passage.
    passages = []
    for m in siens:
        if passages and passages[-1]["fin"] == m["debut"] and not passages[-1]["clos_fin"]:
            passages[-1].update(fin=m["fin"], clos_fin=m["clos_fin"])
        else:
            passages.append(dict(m))
    if not passages:
        return None
    k = max([i for i, p in enumerate(passages) if p["debut"] <= ancre_ms] or [0])
    g = k
    while g > 0 and not passages[g - 1]["clos_fin"]:
        g -= 1
    d = k
    while d < len(passages) - 1 and not passages[d]["clos_fin"]:
        d += 1
    run = passages[g:d + 1]
    segs = []
    for p in run:
        segs += segments(conn, source_id, p["debut"], p["fin"], maintenant_ms)
    en_cours = run[-1]["fin"] >= maintenant_ms
    t = totaux(segs)
    return {
        "no_dossier": no_dossier,
        "passages": [{"debut": ms._ms_local(p["debut"]).strftime("%d/%m %H:%M"),
                      "fin": None if p["fin"] >= maintenant_ms else ms._ms_local(p["fin"]).strftime("%d/%m %H:%M"),
                      "duree_s": int((p["fin"] - p["debut"]) / 1000)} for p in run],
        "debut": ms._ms_local(run[0]["debut"]).strftime("%d/%m %H:%M"),
        "en_cours": en_cours, "clos": run[-1]["clos_fin"],
        "duree_s": int(sum(p["fin"] - p["debut"] for p in run) / 1000),
        "donnees_depuis": None if not segs or segs[0]["debut_ms"] <= run[0]["debut"] + 1000
        else ms._ms_local(segs[0]["debut_ms"]).strftime("%d/%m %H:%M"),
        "totaux": t,
        "compteurs": compteurs_dossier(conn, source_id, no_dossier,
                                       [(p["debut"], min(p["fin"], maintenant_ms)) for p in run],
                                       src["machine"]),
    }


def _releve(b, variable_id, t):
    """Valeur d'un compteur à t (dernière lue avant, sinon première après)."""
    r = b.execute("SELECT valeur FROM signaux WHERE variable_id = ? AND ts_ms <= ? "
                  "ORDER BY ts_ms DESC LIMIT 1", (variable_id, t)).fetchone()
    if not r:
        r = b.execute("SELECT valeur FROM signaux WHERE variable_id = ? AND ts_ms > ? "
                      "ORDER BY ts_ms LIMIT 1", (variable_id, t)).fetchone()
    return ms._num(r["valeur"]) if r else None


def compteurs_dossier(conn, source_id, no_dossier, passages, machine=""):
    """Compteurs de la machine sur les passages du dossier, calage compris :
    compteur au début, mètres, levées (compteur de l'automate dont l'unité est
    « levées », réglée dans Paramètres) et bobines = levées × nombre de
    fronts de la fiche technique. Un compteur remis à zéro pendant un passage
    rend ce passage inconnu plutôt que faux."""
    metres_id = _variable(conn, source_id, "compteur", "m")
    levees_id = _variable(conn, source_id, "compteur", "levées")
    # releve_* : valeur du compteur à la fin du dernier passage. La carte en
    # direct y ajoute ce que le compteur a avancé depuis, sans relire le
    # journal toutes les 3 s.
    sortie = {"compteur_debut": None, "metres": None, "levees": None,
              "fronts": None, "fronts_source": None, "bobines": None,
              "releve_metres": None, "releve_levees": None}
    if not passages:
        return sortie
    with ms.bruts_db() as b:
        def somme(vid):
            if vid is None:
                return None
            total = 0
            for d, f in passages:
                v0, v1 = _releve(b, vid, d), _releve(b, vid, f)
                if v0 is None or v1 is None or v1 < v0:
                    return None
                total += v1 - v0
            return int(round(total))
        if metres_id is not None:
            v = _releve(b, metres_id, passages[0][0])
            sortie["compteur_debut"] = int(round(v)) if v is not None else None
        sortie["metres"] = somme(metres_id)
        sortie["levees"] = somme(levees_id)
        fin = passages[-1][1]
        for cle, vid in (("releve_metres", metres_id), ("releve_levees", levees_id)):
            if vid is not None and sortie[cle.replace("releve_", "")] is not None:
                sortie[cle] = _releve(b, vid, fin)
    if sortie["levees"] is not None:
        try:
            from app.services.coherence_fiche import nb_fronts
            from app.services.outils_demarrage import fiche_du_dossier
            fiche = fiche_du_dossier(conn, no_dossier, machine)
            f = nb_fronts(fiche) if fiche else {"valeur": None}
            if f.get("valeur"):
                sortie["fronts"] = int(f["valeur"])
                sortie["fronts_source"] = f.get("champ")
                sortie["bobines"] = sortie["levees"] * sortie["fronts"]
        except Exception:
            pass
    return sortie


def dossier_en_cours(conn, source_id, maintenant_ms=None):
    """Poste en cours : conducteur et dossier, déclarés dans la vue ou lus
    dans la saisie, avec le bilan du dossier sur tous ses passages."""
    src = _source(conn, source_id)
    maintenant_ms = maintenant_ms if maintenant_ms is not None else int(time.time() * 1000)
    ctx = _contexte(conn, src, source_id, maintenant_ms, maintenant_ms)[0].a(maintenant_ms)
    sortie = {
        "no_dossier": ctx["dossier"], "actif": ctx["actif"], "clos": ctx["clos"],
        "dossier_origine": ctx["dossier_origine"] if ctx["dossier"] else None,
        "conducteur": ctx["conducteur"], "conducteur_origine": ctx["conducteur_origine"],
        "conducteur_depuis": _heure(ctx["conducteur_ms"])[:5] if ctx["conducteur"] else None,
        "operation": ctx["operation"], "bilan": None,
    }
    if ctx["dossier"]:
        sortie["bilan"] = bilan_dossier(conn, source_id, ctx["dossier"], maintenant_ms, maintenant_ms)
    return sortie


def suggestions(conn, source_id):
    """Conducteurs et dossiers proposés à la déclaration : comptes de
    fabrication actifs et opérateurs vus sur la machine depuis 30 jours ;
    dossiers en cours et en attente au planning de la machine."""
    src = conn.execute("SELECT s.machine_id, m.nom FROM machine_sources s JOIN machines m ON m.id = s.machine_id "
                       "WHERE s.id = ?", (source_id,)).fetchone()
    if not src:
        raise LookupError(f"Source {source_id} inconnue.")
    noms = {(r[0] or "").strip() for r in conn.execute(
        "SELECT COALESCE(NULLIF(operateur_lie, ''), nom) FROM users WHERE role = 'fabrication' AND actif = 1")}
    depuis = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%S")
    noms |= {(r[0] or "").strip() for r in conn.execute(
        "SELECT DISTINCT operateur FROM production_data WHERE machine = ? AND date_operation >= ?",
        (src["nom"], depuis))}
    dossiers = [{"no_dossier": r["reference"], "libelle": " · ".join(x for x in (r["client"], r["description"]) if x),
                 "statut": r["statut"]}
                for r in conn.execute(
                    "SELECT reference, client, description, statut FROM planning_entries WHERE machine_id = ? "
                    "AND statut IN ('en_cours', 'attente') ORDER BY statut = 'en_cours' DESC, position LIMIT 20",
                    (src["machine_id"],))]
    return {"conducteurs": sorted(n for n in noms if n), "dossiers": dossiers}


def journal(conn, source_id, jour, maintenant_ms=None):
    """Journal d'un jour (heure de Paris)."""
    try:
        j0 = datetime.strptime(jour, "%Y-%m-%d")
    except (TypeError, ValueError):
        raise ValueError("Jour invalide — format AAAA-MM-JJ.")
    debut, fin = _ms(j0), _ms(j0 + timedelta(days=1))
    segs = segments(conn, source_id, debut, fin, maintenant_ms)
    decls = [{**x, "heure": _heure(x["ts_ms"])} for x in _declarations(source_id, debut, fin)]
    # Dossiers passés ce jour-là, chacun sur tous ses passages.
    dossiers, vus = [], set()
    for sg in reversed(segs):
        if sg["dossier"] and sg["dossier"] not in vus:
            vus.add(sg["dossier"])
            b = bilan_dossier(conn, source_id, sg["dossier"], sg["debut_ms"], maintenant_ms)
            if b:
                dossiers.append(b)
    # Catégorie de chaque cause (nettoyage, arrêt, calage…) : couleur de la ligne.
    from app.services.operations_config import load_operations_dict
    ops = load_operations_dict(conn)
    for sg in segs:
        if sg.get("cause"):
            sg["cause"]["categorie"] = (ops.get(sg["cause"]["code"]) or {}).get("category")
    return {"segments": segs, "totaux": totaux(segs), "declarations": decls, "dossiers": dossiers,
            "saisie_arret_min_s": int(_source(conn, source_id)["saisie_arret_min_s"]),
            "personnel": saisies_personnel(conn, source_id, debut, fin)}


def saisies_personnel(conn, source_id, debut_ms, fin_ms):
    """Arrivées, départs, début et fin de dossier saisis sur la machine ce
    jour-là : affichés dans le journal, jamais comptés comme une période."""
    src = _source(conn, source_id)
    sortie = []
    for x in ms._saisies_machine(conn, src["machine"], ms._ms_local(debut_ms), ms._ms_local(fin_ms - 1)):
        if x["categorie"] not in MACHINE_CATEGORIES_PERSONNEL:
            continue
        t = _ms(x["quand"])
        sortie.append({"ts_ms": t, "heure": _heure(t), "code": x["code"], "operation": x["operation"],
                       "conducteur": x["operateur"] or "", "dossier": x["no_dossier"]})
    return sortie


# ─── Qualification d'un arrêt ────────────────────────────────────────

def qualifier(conn, source_id, evenement_id, code, commentaire, par):
    """Cause et contexte d'un arrêt, gardés dans la base des données machine.
    Code vide : la qualification est retirée (on revient à la saisie)."""
    _source(conn, source_id)
    with ms.historique_db() as h:
        e = h.execute("SELECT id FROM evenements WHERE id = ? AND source_id = ? AND type = 'arret'",
                      (evenement_id, source_id)).fetchone()
        if not e:
            raise LookupError("Arrêt introuvable.")
        code = str(code or "").strip()
        commentaire = " ".join(str(commentaire or "").split())[:COMMENTAIRE_MAX]
        if not code:
            if commentaire:
                raise ValueError("Choisir une cause pour enregistrer un commentaire.")
            h.execute("DELETE FROM qualifications WHERE evenement_id = ?", (evenement_id,))
            h.commit()
            return None
        codes = {c["code"]: c for c in codes_arret(conn)}
        if code not in codes:
            raise ValueError("Code d'arrêt invalide — choisir dans la liste.")
        libelle = f"{code} - {codes[code]['libelle']}"
        le = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        h.execute(
            "INSERT INTO qualifications (evenement_id, code, libelle, commentaire, par, le) "
            "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(evenement_id) DO UPDATE SET code = excluded.code, "
            "libelle = excluded.libelle, commentaire = excluded.commentaire, par = excluded.par, "
            "le = excluded.le", (evenement_id, code, libelle, commentaire or None, par, le))
        h.commit()
    return {"code": code, "libelle": libelle, "commentaire": commentaire, "par": par, "le": le}


# ─── Déclarations du conducteur ──────────────────────────────────────

def _instant(heure, maintenant_ms):
    """« HH:MM » aujourd'hui (Paris) → ms ; vide → maintenant, à la minute
    (une arrivée et un dossier déclarés coup sur coup tombent ensemble)."""
    if not heure:
        return maintenant_ms - maintenant_ms % 60_000
    try:
        h = datetime.strptime(str(heure).strip(), "%H:%M")
    except ValueError:
        raise ValueError("Heure invalide — format HH:MM.")
    now = ms._ms_local(maintenant_ms)
    t = _ms(now.replace(hour=h.hour, minute=h.minute, second=0, microsecond=0))
    if t > maintenant_ms + 60_000:
        raise ValueError("Heure dans le futur.")
    if maintenant_ms - t > DECLARATION_RECUL_H * 3_600_000:
        raise ValueError(f"Heure trop ancienne — {DECLARATION_RECUL_H} h au plus.")
    return t


def declarer(conn, source_id, genre, par, conducteur="", no_dossier="", heure="", maintenant_ms=None):
    """Arrivée, départ ou dossier déclarés depuis la vue En direct. Gardés dans
    la base des données machine : la saisie de production n'est pas écrite."""
    src = _source(conn, source_id)
    if genre not in TYPES_DECLARATION:
        raise ValueError("Déclaration inconnue — arrivée, départ ou dossier.")
    maintenant_ms = maintenant_ms if maintenant_ms is not None else int(time.time() * 1000)
    t = _instant(heure, maintenant_ms)
    conducteur = " ".join(str(conducteur or "").split())[:TEXTE_MAX]
    no_dossier = " ".join(str(no_dossier or "").split())[:TEXTE_MAX]
    if genre == "arrivee" and not conducteur:
        raise ValueError("Indiquer le conducteur qui arrive.")
    if genre == "dossier" and not no_dossier:
        raise ValueError("Indiquer le numéro de dossier.")
    if genre in ("depart", "fin"):
        ctx = _contexte(conn, src, source_id, t, t)[0].a(t)
        if genre == "depart":
            if not ctx["conducteur"]:
                raise ValueError("Aucun conducteur en poste à cette heure.")
            conducteur = ctx["conducteur"]
        else:
            if not ctx["dossier"] or ctx["clos"]:
                raise ValueError("Aucun dossier à terminer à cette heure.")
            no_dossier = ctx["dossier"]
    le = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    with ms.historique_db() as h:
        cur = h.execute(
            "INSERT INTO declarations (source_id, type, ts_ms, conducteur, no_dossier, par, le) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (source_id, genre, t, conducteur or None, no_dossier or None, par, le))
        h.commit()
        ident = cur.lastrowid
    return {"id": ident, "type": genre, "ts_ms": t, "heure": _heure(t), "conducteur": conducteur,
            "no_dossier": no_dossier, "par": par, "le": le}


def retirer_declaration(source_id, declaration_id):
    with ms.historique_db() as h:
        r = h.execute("SELECT id, type, ts_ms, conducteur, no_dossier FROM declarations "
                      "WHERE id = ? AND source_id = ?", (declaration_id, source_id)).fetchone()
        if not r:
            raise LookupError("Déclaration introuvable.")
        h.execute("DELETE FROM declarations WHERE id = ?", (declaration_id,))
        h.commit()
    return dict(r)
