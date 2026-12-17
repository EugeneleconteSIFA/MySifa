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
- calage : après « 01 Démarrer un dossier » ou une opération de calage, tout
  ce qui précède la première marche stable (`marche_stable_s` sans
  interruption) — le calage se déduit du dossier ; un arrêt que le
  conducteur a expliqué par un calage aussi ;
- sans données : le collecteur ne lisait pas l'automate.

Vitesses (choix d'Eugène) :
- vitesse en marche : mètres produits ÷ temps où la machine tourne ;
- vitesse effective : mètres produits ÷ (production + arrêts), arrêts compris.
Le calage et les périodes sans données n'entrent dans aucune des deux.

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
    MACHINE_CODE_DEBUT_DOSSIER,
    MACHINE_TROU_S,
)

# Une saisie plus vieille ne dit plus qui est en poste (comme le rapprochement).
ECART_MAX_MIN = 480
# Une arrivée ou un dossier déclarés sans suite ne valent plus au-delà.
DECLARATION_MAX_H = 14
# Une déclaration se fait à l'heure qu'il est, ou à une heure passée de moins de :
DECLARATION_RECUL_H = 12
TYPES_DECLARATION = ("arrivee", "depart", "dossier")
TEXTE_MAX = 120
# Recherche du début du dossier en cours.
DOSSIER_RECUL_JOURS = 7
COMMENTAIRE_MAX = 500


# ─── Lectures ────────────────────────────────────────────────────────

def _source(conn, source_id):
    r = conn.execute(
        "SELECT s.id, s.arret_duree_min_s, s.marche_stable_s, m.nom AS machine "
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


class Contexte:
    """Dossier et conducteur à un instant, d'après les saisies de production
    et les déclarations faites dans la vue : la plus récente l'emporte. Une
    saisie de plus de 8 h ne dit plus qui est en poste ; une arrivée ou un
    dossier déclarés valent 14 h au plus, un départ efface le conducteur."""

    def __init__(self, saisies, declarations):
        evs = [(_ms(s["quand"]), 0, "saisie", s) for s in saisies]
        evs += [(d["ts_ms"], 1, "declaration", d) for d in declarations]
        self.evs = sorted(evs, key=lambda e: (e[0], e[1]))

    def a(self, t_ms):
        r = {"conducteur": "", "dossier": "", "conducteur_ms": None, "dossier_ms": None,
             "conducteur_origine": None, "dossier_origine": None, "operation": ""}
        for ts, _, genre, e in self.evs:
            if ts > t_ms:
                break
            if genre == "saisie":
                r["operation"] = e["operation"]
                if e["operateur"]:
                    r.update(conducteur=e["operateur"], conducteur_ms=ts, conducteur_origine="saisie")
                if e["no_dossier"]:
                    r.update(dossier=e["no_dossier"], dossier_ms=ts, dossier_origine="saisie")
            elif e["type"] == "arrivee":
                r.update(conducteur=e["conducteur"], conducteur_ms=ts, conducteur_origine="declaration")
            elif e["type"] == "depart":
                r.update(conducteur="", conducteur_ms=ts, conducteur_origine="declaration")
            elif e["type"] == "dossier":
                r.update(dossier=e["no_dossier"], dossier_ms=ts, dossier_origine="declaration")
        for cle in ("conducteur", "dossier"):
            limite = ECART_MAX_MIN * 60_000 if r[cle + "_origine"] == "saisie" else DECLARATION_MAX_H * 3_600_000
            if r[cle] and t_ms - r[cle + "_ms"] > limite:
                r[cle] = ""
        return r


def codes_arret(conn):
    """Codes proposés pour qualifier un arrêt : catégories d'arrêt, puis calage."""
    from app.services.operations_config import load_operations_dict
    ordre = {c: i for i, c in enumerate(MACHINE_CATEGORIES_ARRET + MACHINE_CATEGORIES_CALAGE)}
    sortie = [{"code": c, "libelle": o.get("label") or "", "categorie": o.get("category")}
              for c, o in load_operations_dict(conn).items() if o.get("category") in ordre]
    sortie.sort(key=lambda o: (ordre[o["categorie"]], o["code"]))
    return sortie


def premiere_marche_stable(interruptions, depuis_ms, jusqua_ms, stable_s):
    """Début de la première période sans interruption d'au moins `stable_s`
    après `depuis_ms`, ou None. `interruptions` : [(debut, fin)] triées."""
    t = depuis_ms
    for debut, fin in interruptions:
        if fin <= t:
            continue
        if debut > t and debut - t >= stable_s * 1000:
            return t
        t = max(t, fin)
    if jusqua_ms - t >= stable_s * 1000:
        return t
    return None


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
    saisies = ms._saisies_machine(conn, src["machine"], ms._ms_local(a) - timedelta(minutes=ECART_MAX_MIN),
                                  ms._ms_local(z) + timedelta(minutes=ms.MACHINE_RAPPROCHEMENT_MARGE_MIN))
    decls = _declarations(source_id, a - DECLARATION_MAX_H * 3_600_000, z)
    contexte = Contexte(saisies, decls)
    interruptions = [(e["debut_ms"], e["f"]) for e in grands]
    debuts_calage = [_ms(s["quand"]) for s in saisies
                     if s["code"] == MACHINE_CODE_DEBUT_DOSSIER or s["categorie"] in MACHINE_CATEGORIES_CALAGE]
    debuts_calage += [x["ts_ms"] for x in decls if x["type"] == "dossier"]
    fenetres = []
    for t0 in sorted(set(debuts_calage)):
        if t0 >= z:
            continue
        stable = premiere_marche_stable(interruptions, t0, z, int(src["marche_stable_s"]))
        fenetres.append((t0, stable if stable is not None else z))

    # Coupe aux débuts de calage et aux déclarations (un segment porte un seul
    # dossier, un seul conducteur), puis type calage sur ce qui tombe dedans.
    coupes = sorted({c for f in fenetres for c in f if a < c < z}
                    | {x["ts_ms"] for x in decls if a < x["ts_ms"] < z})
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
        if m["type"] != "trou" and any(f0 <= m["debut_ms"] and m["fin_ms"] <= f1 for f0, f1 in fenetres):
            m["calage_dossier"] = True

    with ms.bruts_db() as b:
        compteur_id = _variable(conn, source_id, "compteur", "m")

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

    sortie = []
    for m in morceaux:
        d, f = m["debut_ms"], m["fin_ms"]
        duree_s = max(0, int(round((f - d) / 1000)))
        if duree_s == 0:
            continue
        v0, v1 = valeurs.get(d), valeurs.get(f)
        metres = round(v1 - v0) if v0 is not None and v1 is not None and v1 >= v0 else None
        ctx = contexte.a(d)
        seg = {
            "type": m["type"], "debut_ms": d, "fin_ms": f, "duree_s": duree_s,
            "debut": _heure(d), "fin": None if m["ouvert"] else _heure(f),
            "en_cours": m["ouvert"], "debut_connu": m.get("debut_connu", True),
            "fin_connue": m.get("fin_connue", True),
            "metres": metres,
            "dossier": ctx["dossier"],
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
            justif, _ = ms.rapprocher(saisies, ms._ms_local(d), ms._ms_local(f))
            q = qualifs.get(m.get("evenement_id"))
            if q:
                seg["cause"] = {"code": q["code"], "libelle": q["libelle"], "commentaire": q["commentaire"] or "",
                                "origine": "qualifie", "par": q["par"], "le": q["le"]}
            elif justif:
                seg["cause"] = {"code": justif["code"], "libelle": justif["operation"], "commentaire": "",
                                "origine": "saisie", "par": justif["operateur"],
                                "le": justif["quand"].strftime("%H:%M")}
            else:
                seg["cause"] = None
            cat = (justif or {}).get("categorie")
            if (q is None and cat in MACHINE_CATEGORIES_CALAGE) or m.get("calage_dossier"):
                seg["type"] = "calage"
        elif m.get("calage_dossier"):
            seg["type"] = "calage"
        sortie.append(seg)
    return sortie


def totaux(segs):
    prod = arret = calage = trou = micro = 0.0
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
            if not s.get("cause"):
                a_qualifier += 1
        elif s["type"] == "calage":
            calage += d
        else:
            trou += d
    marche = prod - micro
    metres = metres_prod if metres_connus else None
    return {
        "production_s": int(prod), "marche_s": int(marche), "micro_s": int(micro),
        "arret_s": int(arret + micro), "arrets_nb": nb_arrets, "a_qualifier": a_qualifier,
        "calage_s": int(calage), "sans_donnees_s": int(trou),
        "metres": metres,
        "vitesse_en_marche": round(metres / (marche / 60)) if metres is not None and marche >= 60 else None,
        "vitesse_effective": round(metres / ((prod + arret) / 60))
        if metres is not None and prod + arret >= 60 else None,
    }


def dossier_en_cours(conn, source_id, maintenant_ms=None):
    """Poste en cours : conducteur et dossier, déclarés dans la vue ou lus
    dans la saisie, avec le bilan du dossier depuis son début (sa
    déclaration, sinon son « Démarrer un dossier »)."""
    src = _source(conn, source_id)
    maintenant_ms = maintenant_ms if maintenant_ms is not None else int(time.time() * 1000)
    now = ms._ms_local(maintenant_ms)
    saisies = ms._saisies_machine(conn, src["machine"], now - timedelta(minutes=ECART_MAX_MIN), now)
    decls = _declarations(source_id, maintenant_ms - DECLARATION_MAX_H * 3_600_000, maintenant_ms + 1)
    ctx = Contexte(saisies, decls).a(maintenant_ms)
    sortie = {
        "no_dossier": ctx["dossier"], "dossier_origine": ctx["dossier_origine"] if ctx["dossier"] else None,
        "conducteur": ctx["conducteur"], "conducteur_origine": ctx["conducteur_origine"] if ctx["conducteur"] else None,
        "conducteur_depuis": _heure(ctx["conducteur_ms"])[:5] if ctx["conducteur"] else None,
        "operation": ctx["operation"], "debut": None, "demarre": False, "donnees_depuis": None, "totaux": None,
    }
    if not ctx["dossier"]:
        return sortie
    if ctx["dossier_origine"] == "declaration":
        debut = ms._ms_local(ctx["dossier_ms"])
        sortie["demarre"] = True
    else:
        r = conn.execute(
            "SELECT MAX(date_operation) FROM production_data WHERE machine = ? AND no_dossier = ? "
            "AND operation_code = ? AND COALESCE(est_annule, 0) = 0 AND date_operation <= ? "
            "AND date_operation >= ?",
            (src["machine"], ctx["dossier"], MACHINE_CODE_DEBUT_DOSSIER, now.strftime("%Y-%m-%dT%H:%M:%S"),
             (now - timedelta(days=DOSSIER_RECUL_JOURS)).strftime("%Y-%m-%dT%H:%M:%S"))).fetchone()
        debut_txt = r[0] if r and r[0] else None
        sortie["demarre"] = bool(debut_txt)
        if not debut_txt:
            r = conn.execute(
                "SELECT MIN(date_operation) FROM production_data WHERE machine = ? AND no_dossier = ? "
                "AND COALESCE(est_annule, 0) = 0 AND date_operation <= ? AND date_operation >= ?",
                (src["machine"], ctx["dossier"], now.strftime("%Y-%m-%dT%H:%M:%S"),
                 (now - timedelta(days=DOSSIER_RECUL_JOURS)).strftime("%Y-%m-%dT%H:%M:%S"))).fetchone()
            debut_txt = r[0]
        debut = datetime.strptime(str(debut_txt)[:19], "%Y-%m-%dT%H:%M:%S")
    segs = segments(conn, source_id, _ms(debut), maintenant_ms, maintenant_ms)
    sortie.update(
        debut=debut.strftime("%d/%m %H:%M"),
        donnees_depuis=None if not segs or segs[0]["debut_ms"] <= _ms(debut) + 1000
        else ms._ms_local(segs[0]["debut_ms"]).strftime("%d/%m %H:%M"),
        totaux=totaux(segs),
    )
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
    return {"segments": segs, "totaux": totaux(segs), "declarations": decls}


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
    if genre == "depart":
        now = ms._ms_local(t)
        saisies = ms._saisies_machine(conn, src["machine"], now - timedelta(minutes=ECART_MAX_MIN), now)
        ctx = Contexte(saisies, _declarations(source_id, t - DECLARATION_MAX_H * 3_600_000, t + 1)).a(t)
        if not ctx["conducteur"]:
            raise ValueError("Aucun conducteur en poste à cette heure.")
        conducteur = ctx["conducteur"]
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
