"""Tâches périodiques de MyStock sur les produits finis.

- `valo_alertes` : rapport des valorisations suspectes (`pf_valo_alertes`),
  envoyé par email depuis la boîte logistique tous les
  `PF_VALO_ALERTE_JOURS` jours (14), le jour et à l'heure de `config.py`.
- `libelles` : remise en forme des désignations (`pf_libelles`), chaque
  semaine.

La boucle `_boucle_taches_stock` de `main.py` appelle `tour()` toutes les
15 minutes, en prod seulement (v1 a quitté le lifespan avant). Une tâche est
due quand on a passé son jour et son heure ET que son dernier passage réussi
est assez ancien : un serveur arrêté le lundi rattrape le mardi. Un échec
d'envoi est retenté au tour suivant, trois fois par jour au plus.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, Optional
from zoneinfo import ZoneInfo

PARIS = ZoneInfo("Europe/Paris")
TABLE = "stock_taches_passages"
MAX_ECHECS_JOUR = 3


def maintenant() -> datetime:
    return datetime.now(PARIS).replace(tzinfo=None)


def _dernier_reussi(conn, tache: str) -> Optional[datetime]:
    r = conn.execute(f"SELECT MAX(passe_le) AS d FROM {TABLE} WHERE tache = ? AND reussi = 1 "
                     "AND declencheur = 'auto'", (tache,)).fetchone()
    try:
        return datetime.fromisoformat(r["d"]) if r and r["d"] else None
    except ValueError:
        return None


def est_due(conn, tache: str, now: datetime, jour_semaine: int, heure: int, intervalle_jours: int) -> bool:
    """Due si le créneau de la semaine (jour + heure) est passé et qu'aucun
    passage n'a réussi depuis le créneau d'il y a `intervalle_jours` - 7
    jours. Le rythme reste calé sur le créneau : un envoi rattrapé le mardi
    ne décale pas le suivant, et rien ne part un autre jour que celui dit,
    sauf rattrapage. `intervalle_jours` : multiple de 7."""
    debut_semaine = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    creneau = debut_semaine + timedelta(days=jour_semaine, hours=heure)
    if now < creneau:
        return False
    dernier = _dernier_reussi(conn, tache)
    if dernier and dernier >= creneau - timedelta(days=max(0, intervalle_jours - 7)):
        return False
    echecs = conn.execute(f"SELECT COUNT(*) FROM {TABLE} WHERE tache = ? AND reussi = 0 AND passe_le >= ?",
                          (tache, now.date().isoformat())).fetchone()[0]
    return echecs < MAX_ECHECS_JOUR


def _tracer(conn, tache: str, declencheur: str, reussi: bool, resultat: Any, erreur: Optional[str]) -> None:
    conn.execute(
        f"INSERT INTO {TABLE} (tache, passe_le, declencheur, reussi, resultat, erreur) VALUES (?,?,?,?,?,?)",
        (tache, maintenant().isoformat(timespec="seconds"), declencheur, 1 if reussi else 0,
         json.dumps(resultat, ensure_ascii=False, default=str) if resultat is not None else None, erreur))
    conn.commit()


# ─── Les deux tâches ─────────────────────────────────────────────────────────

def envoyer_valo_alertes(conn, declencheur: str = "auto", destinataires: Optional[list] = None) -> Dict[str, Any]:
    from config import PF_VALO_ALERTE_A, PF_VALO_ALERTE_DE, public_base_url
    from app.services import pf_valo_alertes as pva
    from app.services.email_service import send_email

    a = destinataires or PF_VALO_ALERTE_A
    res = pva.detecter(conn)
    mail = pva.construire_email(res, public_base_url())
    ok = send_email(a, mail["sujet"], mail["html"], from_upn=PF_VALO_ALERTE_DE)
    bilan = {"alertes": len(res["alertes"]), "sans_prix": len(res["sans_prix"]), "destinataires": a,
             "sujet": mail["sujet"]}
    _tracer(conn, "valo_alertes", declencheur, ok, bilan,
            None if ok else "Envoi refusé par le serveur de messagerie.")
    return dict(bilan, envoye=ok)


def appliquer_libelles(conn, declencheur: str = "auto") -> Dict[str, Any]:
    from app.services import erp_mirror, pf_libelles

    if erp_mirror.miroir_present():
        with erp_mirror.get_erp_db() as erp:
            bilan = pf_libelles.appliquer(conn, erp)
    else:
        bilan = pf_libelles.appliquer(conn, None)
    _tracer(conn, "libelles", declencheur, True, bilan, None)
    return bilan


def tour(get_db: Callable) -> Dict[str, Any]:
    """Appelé par la boucle de `main.py`."""
    from config import (PF_LIBELLES_HEURE, PF_LIBELLES_JOUR_SEMAINE, PF_VALO_ALERTE_HEURE,
                        PF_VALO_ALERTE_JOUR_SEMAINE, PF_VALO_ALERTE_JOURS)

    out: Dict[str, Any] = {}
    with get_db() as conn:
        now = maintenant()
        # Les libellés d'abord : le rapport du même matin les montre propres.
        if est_due(conn, "libelles", now, PF_LIBELLES_JOUR_SEMAINE, PF_LIBELLES_HEURE, 7):
            try:
                out["libelles"] = appliquer_libelles(conn)
            except Exception as e:  # tracé, retenté au tour suivant
                _tracer(conn, "libelles", "auto", False, None, "%s: %s" % (type(e).__name__, e))
                out["libelles"] = {"erreur": str(e)}
        if est_due(conn, "valo_alertes", now, PF_VALO_ALERTE_JOUR_SEMAINE, PF_VALO_ALERTE_HEURE,
                   PF_VALO_ALERTE_JOURS):
            try:
                out["valo_alertes"] = envoyer_valo_alertes(conn)
            except Exception as e:
                _tracer(conn, "valo_alertes", "auto", False, None, "%s: %s" % (type(e).__name__, e))
                out["valo_alertes"] = {"erreur": str(e)}
    return out


def historique(conn, limite: int = 20) -> list:
    rows = conn.execute(f"SELECT tache, passe_le, declencheur, reussi, resultat, erreur FROM {TABLE} "
                        "ORDER BY id DESC LIMIT ?", (limite,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["resultat"] = json.loads(d["resultat"]) if d["resultat"] else None
        except ValueError:
            pass
        out.append(d)
    return out
