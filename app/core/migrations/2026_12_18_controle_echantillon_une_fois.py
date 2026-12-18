"""
Inspection des produits finis : échantillon une seule fois par dossier, tenue
d'encre retirée (18/12/2026).

Retours de l'atelier :

- « Échantillon dans le dossier » : une fois la bande rangée dans le dossier,
  la question ne revient plus aux contrôles suivants de ce dossier. Elle
  reçoit `une_fois_par_dossier` (case « Une seule fois par dossier » de
  MyMaintenance) : la saisie prod l'écarte dès qu'une validation sur le
  dossier l'a reçue avec « Fait ».
- « Tenue d'encre » : retirée du contrôle. Les validations passées gardent
  leur réponse : chacune a la photo de son questionnaire
  (`maintenance_alert_acks.questionnaire`), et les réponses se rangent par
  identifiant de question (`alertes_questionnaire.py`).

Rejouable : une question déjà marquée ou déjà retirée n'est pas retouchée.
Le reste se règle ensuite dans MyMaintenance.
"""

import json

NOM = "controle_echantillon_une_fois_sans_encre"
DEPEND = ["controle_encre_si_imprime"]


def _norm(s):
    return " ".join(str(s or "").strip().lower().split())


def appliquer(conn):
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    if "maintenance_alerts" not in tables:
        print(f"[MySifa] migration {NOM} : table absente, rien à faire.")
        return
    marquees = retirees = 0
    for r in conn.execute(
        """SELECT id, params FROM maintenance_alerts
           WHERE LOWER(nom) LIKE '%inspection%produits%finis%'"""
    ).fetchall():
        try:
            params = json.loads(r[1] or "{}")
        except (TypeError, ValueError):
            continue
        if not isinstance(params, dict):
            continue
        checklist = params.get("checklist") or {}
        items = checklist.get("items") or []
        if not isinstance(items, list):
            continue
        garder = []
        change = False
        for it in items:
            lib = _norm(it.get("label")) if isinstance(it, dict) else ""
            if lib.startswith("tenue d") and "encre" in lib:
                retirees += 1
                change = True
                continue
            if lib.startswith("échantillon") and not it.get("une_fois_par_dossier"):
                it["une_fois_par_dossier"] = True
                marquees += 1
                change = True
            garder.append(it)
        if change:
            checklist["items"] = garder
            params["checklist"] = checklist
            conn.execute("UPDATE maintenance_alerts SET params = ? WHERE id = ?",
                         (json.dumps(params, ensure_ascii=False), r[0]))
    conn.commit()
    print(f"[MySifa] migration {NOM} : {marquees} question(s) marquée(s), {retirees} retirée(s).")
