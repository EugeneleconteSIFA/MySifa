"""
Inspection des produits finis : tests visuels et tests techniques validés
chacun de leur côté (10/12/2026).

Décision d'Eugène : « deux horloges ». Le conducteur valide ses tests
visuels quand il les a faits, ses tests techniques quand il les a faits ;
chaque partie a son échéance, son historique et son badge dans la colonne de
la saisie prod.

L'alerte est coupée en deux alertes périodiques de MyMaintenance, ce qui
donne à chacune son échéance sans toucher au calcul (`_periodic_due_dt` part
du dernier acquittement de l'alerte sur la machine) :

- l'alerte d'origine garde son identifiant, ses questions techniques et tout
  son historique (chaque validation passée garde la photo de son
  questionnaire, donc se relit comme avant) ; elle devient « … · tests
  techniques » ;
- une nouvelle alerte, copie de réglages (intervalle, machines, placement,
  description), reçoit les questions visuelles et s'appelle « … · tests
  visuels ». Sans validation passée, son échéance part du début de la
  production en cours, comme toute alerte neuve.

`params.partie` (« visuel » ou « technique ») marque chaque moitié : la
colonne s'en sert pour l'ordre et le libellé des badges, et la migration
pour ne pas couper deux fois. Rejouable.
"""

import json
from datetime import datetime
from zoneinfo import ZoneInfo

NOM = "controle_produit_deux_parties"
DEPEND = ["controle_sans_grammage_papier"]


def appliquer(conn):
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    if "maintenance_alerts" not in tables:
        print(f"[MySifa] migration {NOM} : table absente, rien à faire.")
        return
    cols = [r[1] for r in conn.execute("PRAGMA table_info(maintenance_alerts)").fetchall()]
    maintenant = datetime.now(ZoneInfo("Europe/Paris")).strftime("%Y-%m-%dT%H:%M:%S")
    coupees = 0
    for r in conn.execute(
        """SELECT * FROM maintenance_alerts
           WHERE LOWER(nom) LIKE '%inspection%produits%finis%'"""
    ).fetchall():
        ligne = dict(zip(cols, r))
        try:
            params = json.loads(ligne.get("params") or "{}")
        except (TypeError, ValueError):
            continue
        if not isinstance(params, dict) or params.get("partie"):
            continue
        checklist = params.get("checklist")
        if not isinstance(checklist, dict):
            continue
        items = [it for it in (checklist.get("items") or []) if isinstance(it, dict)]
        visuels = [it for it in items if it.get("visuel")]
        techniques = [it for it in items if not it.get("visuel")]
        if not visuels or not techniques:
            continue
        nom = (ligne.get("nom") or "").strip()

        p_tech = json.loads(json.dumps(params))
        p_tech["checklist"]["items"] = techniques
        p_tech["partie"] = "technique"
        conn.execute("UPDATE maintenance_alerts SET nom = ?, params = ? WHERE id = ?",
                     (nom + " · tests techniques", json.dumps(p_tech, ensure_ascii=False), ligne["id"]))

        p_vis = json.loads(json.dumps(params))
        p_vis["checklist"]["items"] = visuels
        p_vis["partie"] = "visuel"
        neuve = {k: v for k, v in ligne.items() if k not in ("id", "last_ack_at")}
        neuve["nom"] = nom + " · tests visuels"
        neuve["params"] = json.dumps(p_vis, ensure_ascii=False)
        if "created_at" in neuve:
            neuve["created_at"] = maintenant
        if "updated_at" in neuve:
            neuve["updated_at"] = maintenant
        noms = list(neuve.keys())
        conn.execute(
            "INSERT INTO maintenance_alerts (" + ", ".join(noms) + ") VALUES (" + ", ".join("?" for _ in noms) + ")",
            [neuve[k] for k in noms],
        )
        coupees += 1
    conn.commit()
    print(f"[MySifa] migration {NOM} : {coupees} contrôle(s) coupé(s) en deux.")
