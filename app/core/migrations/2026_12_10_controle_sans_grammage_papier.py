"""
« Grammage papier » retiré de l'Inspection des produits finis (10/12/2026).

Décision d'Eugène : la question ne se pose plus au contrôle. Le grammage du
papier reste dans la calculette Poids de colle, où il sert au calcul.

Les réponses déjà données restent dans l'historique : elles sont rattachées
à la question par son identifiant (`alertes_questionnaire`), pas par sa
position, donc les questions suivantes ne se décalent pas. Rejouable : une
fois la question retirée, il n'y a plus rien à faire.
"""

import json

NOM = "controle_sans_grammage_papier"
DEPEND = ["controle_encre_si_imprime"]


def _norm(s):
    return " ".join(str(s or "").strip().lower().split())


def appliquer(conn):
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    if "maintenance_alerts" not in tables:
        print(f"[MySifa] migration {NOM} : table absente, rien à faire.")
        return
    retirees = 0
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
        checklist = params.get("checklist")
        if not isinstance(checklist, dict):
            continue
        items = checklist.get("items") or []
        gardes = [it for it in items
                  if not (isinstance(it, dict) and _norm(it.get("label")) == "grammage papier")]
        if len(gardes) == len(items):
            continue
        retirees += len(items) - len(gardes)
        checklist["items"] = gardes
        conn.execute("UPDATE maintenance_alerts SET params = ? WHERE id = ?",
                     (json.dumps(params, ensure_ascii=False), r[0]))
    conn.commit()
    print(f"[MySifa] migration {NOM} : {retirees} question(s) retirée(s).")
