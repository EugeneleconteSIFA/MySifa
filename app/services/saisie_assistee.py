"""
Saisie de production assistée par l'automate.

La machine PROPOSE, une personne VALIDE d'un geste : rien n'entre dans
`production_data` sans validation (décision d'Eugène, 17/12/2026). C'est la
seule écriture dans la saisie de tout le chantier données machine.

Deux propositions :

1. Arrêt non saisi : l'arrêt détecté devient une ligne d'arrêt à son heure de
   début, avec le code choisi, puis une ligne de reprise à son heure de fin
   (s'il est fini). Écrites au nom du conducteur de la saisie en vigueur au
   début de l'arrêt, sur son dossier.
2. Machine repartie : la saisie en cours est un calage, un début de dossier
   ou un arrêt, et la machine tourne sans interruption depuis au moins
   `marche_stable_s` → production (après calage ou début de dossier) ou
   reprise (après un arrêt), à l'heure où elle est repartie. Le calage se
   déduit ainsi du dossier : tout ce qui précède la première marche stable.

Et un état de la saisie en cours : depuis quand, métrage machine, vitesse
moyenne, arrêts depuis.

Chaque validation revérifie la proposition au moment d'écrire : une saisie
faite entre-temps par le conducteur l'emporte (409), jamais de doublon.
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
    MACHINE_CODE_PRODUCTION,
    MACHINE_CODE_REPRISE,
    MACHINE_TROU_S,
    classify_operation,
)

# Une saisie plus vieille ne dit plus qui est en poste (comme le rapprochement).
ECART_MAX_MIN = 480
_FMT = "%Y-%m-%dT%H:%M:%S"


class Conflit(Exception):
    """La proposition ne tient plus (déjà saisi, conducteur inconnu…)."""


def _source(conn, source_id):
    r = conn.execute(
        "SELECT s.id, s.arret_duree_min_s, s.marche_stable_s, m.nom AS machine "
        "FROM machine_sources s JOIN machines m ON m.id = s.machine_id WHERE s.id = ?",
        (source_id,)).fetchone()
    if not r:
        raise LookupError(f"Source {source_id} inconnue.")
    return r


def _ms(dt):
    """datetime naïve heure de Paris → ms UTC."""
    return int(dt.replace(tzinfo=ms._tz()).timestamp() * 1000)


def _operations(conn):
    from app.services.operations_config import load_operations_dict
    return load_operations_dict(conn)


def _libelle_operation(ops, code):
    o = ops.get(code)
    if not o:
        raise ValueError(f"Code {code} absent du référentiel des opérations (Paramètres › Opérations).")
    return f"{code} - {o.get('label') or ''}".strip()


def codes_arret(conn):
    """Codes proposés pour qualifier un arrêt : catégories d'arrêt puis calage."""
    ordre = {c: i for i, c in enumerate(MACHINE_CATEGORIES_ARRET + MACHINE_CATEGORIES_CALAGE)}
    sortie = [{"code": c, "libelle": o.get("label") or "", "categorie": o.get("category")}
              for c, o in _operations(conn).items() if o.get("category") in ordre]
    sortie.sort(key=lambda o: (ordre[o["categorie"]], o["code"]))
    return sortie


def _en_vigueur(conn, machine, quand):
    lignes = ms._saisies_machine(conn, machine, quand - timedelta(minutes=ECART_MAX_MIN), quand)
    return lignes[-1] if lignes else None


def _detection(source_id):
    with ms.historique_db() as h:
        r = h.execute("SELECT etat FROM detection WHERE source_id = ?", (source_id,)).fetchone()
    return json.loads(r["etat"]) if r else {}


def _interruptions(source_id, depuis_ms, maintenant_ms, duree_min_s):
    """Arrêts d'au moins `duree_min_s` (ou en cours) et trous qui touchent
    [depuis, maintenant], en [(debut, fin, type)] ; fin = maintenant si ouvert.
    Un micro-arrêt n'interrompt pas la marche."""
    etat = _detection(source_id)
    muet = None
    if etat.get("marqueurs") and etat.get("dernier_vu") is not None \
            and maintenant_ms - etat["dernier_vu"] > MACHINE_TROU_S * 1000:
        muet = etat["dernier_vu"]
    with ms.historique_db() as h:
        evs = [dict(r) for r in h.execute(
            "SELECT type, debut_ms, fin_ms FROM evenements WHERE source_id = ? "
            "AND type IN ('arret', 'trou') AND debut_ms < ? AND (fin_ms IS NULL OR fin_ms > ?) "
            "ORDER BY debut_ms", (source_id, maintenant_ms, depuis_ms))]
    sortie = []
    for e in evs:
        fin = e["fin_ms"]
        if fin is None:
            fin = muet if muet is not None and muet > e["debut_ms"] else maintenant_ms
        if e["type"] == "arret" and e["fin_ms"] is not None \
                and (e["fin_ms"] - e["debut_ms"]) / 1000 < duree_min_s:
            continue
        sortie.append((e["debut_ms"], fin, e["type"]))
    if muet is not None:
        sortie.append((muet, maintenant_ms, "trou"))
    sortie.sort()
    return sortie


def premiere_marche_stable(interruptions, depuis_ms, maintenant_ms, stable_s):
    """Début de la première période sans interruption d'au moins `stable_s`
    après `depuis_ms`, ou None."""
    t = depuis_ms
    for debut, fin, _ in interruptions:
        if fin <= t:
            continue
        if debut > t and debut - t >= stable_s * 1000:
            return t
        t = max(t, fin)
    if maintenant_ms - t >= stable_s * 1000:
        return t
    return None


def _code_reprise(saisie):
    """Ce qui se saisit quand la machine repart après `saisie`, ou None."""
    if saisie["code"] == MACHINE_CODE_DEBUT_DOSSIER or saisie["categorie"] in MACHINE_CATEGORIES_CALAGE:
        return MACHINE_CODE_PRODUCTION
    if saisie["categorie"] in MACHINE_CATEGORIES_ARRET:
        return MACHINE_CODE_REPRISE
    return None


def _compteur(conn, source_id, depuis_ms):
    """Mètres passés depuis `depuis_ms` d'après la variable compteur en mètres
    de la source (rôle « compteur », unité « m »). None si inconnu ou si le
    compteur a été remis à zéro entre-temps."""
    r = conn.execute(
        "SELECT id FROM machine_variables WHERE source_id = ? AND role = 'compteur' "
        "AND lower(COALESCE(unite, '')) = 'm' ORDER BY ordre, id LIMIT 1", (source_id,)).fetchone()
    if not r:
        return None
    with ms.bruts_db() as b:
        a = b.execute("SELECT valeur FROM signaux WHERE variable_id = ? AND ts_ms <= ? "
                      "ORDER BY ts_ms DESC LIMIT 1", (r["id"], depuis_ms)).fetchone()
    with ms.historique_db() as h:
        z = h.execute("SELECT valeur FROM courant WHERE variable_id = ?", (r["id"],)).fetchone()
    v0 = ms._num(a["valeur"]) if a else None
    v1 = ms._num(z["valeur"]) if z else None
    if v0 is None or v1 is None or v1 < v0:
        return None
    return v1 - v0


def etat_saisie(conn, source_id, maintenant_ms=None):
    """Saisie en vigueur sur la machine de la source, ce que la machine a fait
    depuis, et la proposition « machine repartie » s'il y en a une."""
    src = _source(conn, source_id)
    maintenant_ms = maintenant_ms if maintenant_ms is not None else int(time.time() * 1000)
    s = _en_vigueur(conn, src["machine"], ms._ms_local(maintenant_ms))
    if not s:
        return {"saisie": None, "proposition": None}
    t0 = _ms(s["quand"])
    inter = _interruptions(source_id, t0, maintenant_ms, int(src["arret_duree_min_s"]))
    arret_s = trou_s = 0.0
    nb = 0
    for debut, fin, type_ in inter:
        d = max(0, min(fin, maintenant_ms) - max(debut, t0)) / 1000
        # La saisie est à la seconde, l'automate à la milliseconde : un arrêt
        # fini dans la seconde même de la saisie ne la concerne pas.
        if d < 1:
            continue
        if type_ == "trou":
            trou_s += d
        else:
            arret_s += d
            nb += 1
    ecoule_s = max(0, (maintenant_ms - t0) / 1000)
    marche_s = max(0.0, ecoule_s - arret_s - trou_s)
    metres = _compteur(conn, source_id, t0)
    saisie = {
        "id": s["id"], "operation": s["operation"], "code": s["code"],
        "categorie": s["categorie"], "operateur": s["operateur"], "no_dossier": s["no_dossier"],
        "heure": s["quand"].strftime("%H:%M"), "depuis_s": int(ecoule_s),
        "arrets_nb": nb, "arrets_s": int(arret_s), "sans_donnees_s": int(trou_s),
        "metres": None if metres is None else round(metres),
        "vitesse_moyenne": round(metres / (ecoule_s / 60)) if metres is not None and ecoule_s >= 60 else None,
        "vitesse_en_marche": round(metres / (marche_s / 60)) if metres is not None and marche_s >= 60 else None,
    }
    proposition = None
    code = _code_reprise(s)
    if code:
        debut = premiere_marche_stable(inter, t0, maintenant_ms, int(src["marche_stable_s"]))
        if debut is not None:
            ops = _operations(conn)
            proposition = {"debut_ms": debut, "heure": ms._ms_local(debut).strftime("%H:%M:%S"),
                           "code": code, "operation": _libelle_operation(ops, code)}
    return {"saisie": saisie, "proposition": proposition}


def _inserer(conn, base, quand, operation, valide_par, note):
    """Une ligne de saisie au nom du conducteur de `base` (saisie en vigueur),
    sur son dossier. Même forme qu'une saisie de l'écran de fabrication, avec
    la trace de qui l'a validée (`modifie_par` : son compte, comme un ajout
    manuel ; `modifie_note` : son nom et ce que l'automate a vu)."""
    cl = classify_operation(operation)
    date_op = quand.strftime(_FMT)
    data = {"operateur": base["operateur"], "date_operation": date_op, "operation": operation,
            "no_dossier": base["no_dossier"] or None, "machine": base["machine"],
            "source": "automate"}
    cur = conn.execute(
        """INSERT INTO production_data
           (import_id, operateur, date_operation, operation, operation_code,
            operation_severity, operation_category, machine, no_dossier, client,
            designation, quantite_a_traiter, quantite_traitee, service,
            commentaire, data, est_manuel, modifie_par, modifie_le, modifie_note)
           VALUES (NULL,?,?,?,?,?,?,?,?,?,?,0,0,'fabrication',NULL,?,1,?,?,?)""",
        (base["operateur"], date_op, operation, cl["code"], cl["severity"], cl["category"],
         base["machine"], base["no_dossier"] or None, base.get("client"), base.get("designation"),
         json.dumps(data, ensure_ascii=False), valide_par,
         datetime.now().isoformat(timespec="seconds"), note))
    new_id = cur.lastrowid
    try:
        from app.services.lien_saisie_planning import rattacher
        rattacher(conn, new_id)
    except Exception:
        ms.journal.exception("Saisie assistée : rattachement planning non posé (%s).", new_id)
    return new_id


def valider_arret(conn, source_id, evenement_id, code, valide_par, maintenant_ms=None, compte=None):
    """Arrêt détecté non saisi → ligne d'arrêt à son début (code choisi), puis
    reprise à sa fin s'il est fini. Renvoie les ids créés."""
    src = _source(conn, source_id)
    maintenant_ms = maintenant_ms if maintenant_ms is not None else int(time.time() * 1000)
    code = str(code or "").strip()
    if code not in {c["code"] for c in codes_arret(conn)}:
        raise ValueError("Code d'arrêt invalide — choisir dans la liste.")
    with ms.historique_db() as h:
        e = h.execute("SELECT debut_ms, fin_ms, fin_connue FROM evenements "
                      "WHERE id = ? AND source_id = ? AND type = 'arret'",
                      (evenement_id, source_id)).fetchone()
    if not e:
        raise LookupError("Arrêt introuvable.")
    debut = ms._ms_local(e["debut_ms"])
    fin = ms._ms_local(e["fin_ms"]) if e["fin_ms"] is not None and e["fin_connue"] else None
    borne = fin or ms._ms_local(maintenant_ms)
    saisies = ms._saisies_machine(conn, src["machine"], debut - timedelta(minutes=ECART_MAX_MIN),
                                  borne + timedelta(hours=1))
    justif, base = ms.rapprocher(saisies, debut, borne)
    if justif:
        raise Conflit(f"Arrêt déjà saisi : « {justif['operation']} » à {justif['quand']:%H:%M}.")
    if not base:
        raise Conflit("Aucune saisie en cours sur la machine au début de l'arrêt : conducteur inconnu.")
    base = {**base, "machine": src["machine"]}
    ops = _operations(conn)
    note = (f"Arrêt détecté par l'automate {debut:%H:%M:%S}"
            + (f" → {fin:%H:%M:%S}" if fin else "") + f", validé par {valide_par}")
    ids = [_inserer(conn, base, debut, _libelle_operation(ops, code), compte or valide_par, note)]
    if fin:
        ids.append(_inserer(conn, base, fin, _libelle_operation(ops, MACHINE_CODE_REPRISE),
                            compte or valide_par, note))
    conn.commit()
    return ids


def valider_reprise(conn, source_id, debut_ms, valide_par, maintenant_ms=None, compte=None):
    """Proposition « machine repartie » → production ou reprise à l'heure où
    la machine est repartie. `debut_ms` : l'heure proposée à l'écran, qui doit
    être encore celle que MySifa propose."""
    src = _source(conn, source_id)
    e = etat_saisie(conn, source_id, maintenant_ms)
    p = e["proposition"]
    if not p or p["debut_ms"] != int(debut_ms):
        raise Conflit("La proposition a changé : la liste vient d'être rechargée.")
    s = e["saisie"]
    base = _en_vigueur(conn, src["machine"], ms._ms_local(p["debut_ms"]))
    if not base or base["id"] != s["id"]:
        raise Conflit("Une saisie a été faite entre-temps : la liste vient d'être rechargée.")
    base = {**base, "machine": src["machine"]}
    note = (f"Machine repartie à {p['heure']} d'après l'automate "
            f"(après « {s['operation']} »), validé par {valide_par}")
    new_id = _inserer(conn, base, ms._ms_local(p["debut_ms"]), p["operation"], compte or valide_par, note)
    conn.commit()
    return new_id
