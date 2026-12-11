"""
Tenue d'encre et test visuel d'impression seulement sur un dossier imprimé
(10/12/2026).

Dans l'« Inspection des produits finis », « Tenue d'encre » et le test visuel
« Impression : centrage, sens et couleur Pantone » n'ont pas de sens sur une
étiquette vierge. Ils reçoivent `si_imprime` : la saisie prod les écarte
quand la fiche technique du dossier est sans impression
(compteur de couleurs à zéro et aucune tête renseignée,
`poids_colle.imprime()`). Fiche absente ou muette : la question reste.

Réglable ensuite dans MyMaintenance (case « Seulement si le dossier est
imprimé » de chaque question). Rejouable : une question déjà marquée n'est
pas retouchée, et rien n'est démarqué.
"""

import json

NOM = "controle_encre_si_imprime"
DEPEND = ["controle_produit_panneau"]


def _norm(s):
    return " ".join(str(s or "").strip().lower().split())


def appliquer(conn):
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    if "maintenance_alerts" not in tables:
        print(f"[MySifa] migration {NOM} : table absente, rien à faire.")
        return
    marquees = 0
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
        items = (params.get("checklist") or {}).get("items") or []
        change = False
        for it in items:
            lib = _norm(it.get("label")) if isinstance(it, dict) else ""
            vise = "encre" in lib or (it.get("visuel") and lib.startswith("impression"))
            if vise and not it.get("si_imprime"):
                it["si_imprime"] = True
                change = True
                marquees += 1
        if change:
            conn.execute("UPDATE maintenance_alerts SET params = ? WHERE id = ?",
                         (json.dumps(params, ensure_ascii=False), r[0]))
    conn.commit()
    print(f"[MySifa] migration {NOM} : {marquees} question(s) marquée(s).")
