from datetime import datetime
from collections import defaultdict
from database import parse_datetime
import config as _cfg
from config import (
    CODES_CALAGE, CODE_PRODUCTION, CODE_REPRISE, CODE_DEBUT_DOS, CODE_FIN_DOS,
    CODE_ANNUL_DOS,
)

# ─── Calcul temps par dossier ─────────────────────────────────────
def compute_dossier_times(rows):
    """
    Pour chaque dossier (no_dossier + operateur + jour), calcule :
    - temps_calage   : durée cumulée du code 02
    - temps_prod     : durée cumulée des codes 03 + 88 (reprise)
    - temps_total    : de Début dossier (01) à Fin dossier (89), hors calage
    - temps_total_avec_calage : de 01 à 89 calage compris

    Une annulation de dossier (90) borne la session exactement comme un 89 :
    le temps passé et la matière engagée sont réels, seule la livraison du
    dossier n'a pas eu lieu. La session est alors marquée `annule=True`.
    La durée d'une opération = écart jusqu'à l'opération suivante du même opérateur/jour.

    Délai de réaction (`config.PROD_DELAI_REACTION_CALAGE_MIN`) : quand un
    calage est directement suivi d'une production du même dossier, le clic
    « Production » arrive après le vrai démarrage. Ce délai passe du calage à
    la production, sans dépasser la durée du calage. Chaque session porte le
    total déplacé dans `delai_reaction_min`.
    """
    delai_reaction = max(0.0, float(getattr(_cfg, "PROD_DELAI_REACTION_CALAGE_MIN", 0) or 0))
    # Calage saisi alors que le dossier avait déjà produit (changement de
    # contre-partie en cours de dossier) : compté en production.
    try:
        from app.services.calage_cloture import calages_en_production
        en_prod = calages_en_production(rows)
    except Exception:
        en_prod = set()
    # Grouper par opérateur + jour, trier
    by_op_day = defaultdict(list)
    for r in rows:
        op = r["operateur"] or "?"
        dt = parse_datetime(r["date_operation"])
        day_key = dt.date().isoformat() if dt else (r["date_operation"] or "")[:10]
        by_op_day[(op, day_key)].append((dt, r))

    # dossier_times[dos_key] = dict accumulateur
    dossier_times = defaultdict(lambda: {
        "temps_calage_min": 0.0,
        "temps_prod_min": 0.0,
        "temps_arret_min": 0.0,
        "temps_nettoyage_min": 0.0,
        "temps_total_min": None,
        "temps_total_calage_min": None,
        "debut_ts": None,
        "fin_ts": None,
        "no_dossier": None,
        "operateur": None,
        "jour": None,
        "machine": None,
        "client": None,
        "designation": None,
        "quantite_a_traiter": 0,
        "quantite_traitee": 0,
        "annule": False,
        "delai_reaction_min": 0.0,
    })

    for (operateur, jour), items in by_op_day.items():
        items_sorted = sorted(
            items,
            key=lambda x: (x[0] if x[0] else datetime.min, int(x[1].get("id") or 0)),
        )
        # Pré-calculer le prochain dt non-None pour éviter la recherche O(n)
        # à chaque i (sinon on tombe sur O(n^2) dans un groupe).
        next_dt_after = [None] * len(items_sorted)
        next_dt = None
        for idx in range(len(items_sorted) - 1, -1, -1):
            next_dt_after[idx] = next_dt
            if items_sorted[idx][0] is not None:
                next_dt = items_sorted[idx][0]

        for i, (dt, r) in enumerate(items_sorted):
            code  = r.get("operation_code", "")
            dos   = r.get("no_dossier", "") or ""
            if not dos or dos in ("0",):
                continue

            dos_key = (operateur, jour, dos)
            acc = dossier_times[dos_key]
            acc["no_dossier"]        = dos
            acc["operateur"]         = operateur
            acc["jour"]              = jour
            acc["machine"]           = r.get("machine", "") or acc["machine"]
            acc["client"]            = r.get("client", "") or acc["client"]
            acc["designation"]       = r.get("designation", "") or acc["designation"]

            if r.get("quantite_a_traiter", 0):
                acc["quantite_a_traiter"] = r["quantite_a_traiter"]
            if r.get("quantite_traitee", 0):
                acc["quantite_traitee"] = r["quantite_traitee"]

            # Bornes du dossier
            if code == CODE_DEBUT_DOS and dt:
                if acc["debut_ts"] is None or dt < acc["debut_ts"]:
                    acc["debut_ts"] = dt
            if code in (CODE_FIN_DOS, CODE_ANNUL_DOS) and dt:
                if acc["fin_ts"] is None or dt > acc["fin_ts"]:
                    acc["fin_ts"] = dt
                if code == CODE_ANNUL_DOS:
                    acc["annule"] = True

            # Durée de cette opération = écart avec la suivante du même opérateur/jour
            if dt is None:
                continue
            next_dt = next_dt_after[i]
            if next_dt is None:
                continue
            delta_min = (next_dt - dt).total_seconds() / 60.0
            if delta_min < 0 or delta_min > 480:   # ignorer écarts > 8h (pause, fin de journée)
                continue

            cat = str(r.get("operation_category") or "")
            if r.get("id") in en_prod:
                acc["temps_prod_min"] += delta_min
            elif code in CODES_CALAGE:
                # Calage suivi directement d'une production du même dossier :
                # le délai de réaction appartient à la production.
                rendu = 0.0
                if delai_reaction > 0:
                    suiv = next((x for x in items_sorted[i + 1:] if x[0] is not None), None)
                    if (suiv is not None
                            and str(suiv[1].get("operation_code") or "") == CODE_PRODUCTION
                            and (suiv[1].get("no_dossier") or "") == dos):
                        rendu = min(delai_reaction, delta_min)
                acc["temps_calage_min"] += delta_min - rendu
                acc["temps_prod_min"] += rendu
                acc["delai_reaction_min"] += rendu
            elif code in (CODE_PRODUCTION, CODE_REPRISE):
                acc["temps_prod_min"] += delta_min
            elif cat == "arret":
                # Les arrêts machine entrent dans le temps "prod effectif" qui
                # sert de dénominateur à la vitesse.
                acc["temps_arret_min"] += delta_min
            elif cat == "nettoyage":
                # Poste à part entière depuis le 26/08/2026 : il était compté
                # en calage pour le seul code 67, et nulle part pour les codes
                # 61 et 77 — donc invisible dans la durée par catégorie alors
                # qu'il pesait dans la durée totale.
                acc["temps_nettoyage_min"] += delta_min

    # Calculer temps totaux à partir des bornes 01→89
    results = []
    for dos_key, acc in dossier_times.items():
        if acc["debut_ts"] and acc["fin_ts"] and acc["fin_ts"] > acc["debut_ts"]:
            total_avec_calage = (acc["fin_ts"] - acc["debut_ts"]).total_seconds() / 60.0
            acc["temps_total_calage_min"] = round(total_avec_calage, 1)
            acc["temps_total_min"]        = round(max(0, total_avec_calage - acc["temps_calage_min"]), 1)
        acc["temps_calage_min"]    = round(acc["temps_calage_min"],    1)
        acc["temps_prod_min"]      = round(acc["temps_prod_min"],      1)
        acc["temps_arret_min"]     = round(acc["temps_arret_min"],     1)
        acc["temps_nettoyage_min"] = round(acc["temps_nettoyage_min"], 1)
        acc["delai_reaction_min"]  = round(acc["delai_reaction_min"],  1)
        results.append(acc)

    return results