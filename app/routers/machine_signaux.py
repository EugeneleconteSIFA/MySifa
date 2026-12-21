"""
Réception des données machine poussées par le collecteur OPC UA.

Authentification : header X-Api-Key, portée `machine:write` (Paramètres ›
Clés API › « Collecteur machine »). Le collecteur tourne sur un poste du
réseau SIFA : le VPS ne voit pas les automates, c'est le poste qui pousse.

  GET  /api/bridge/machine/config/{source_id} → ce qu'il faut lire, et comment
  POST /api/bridge/machine/signaux            → un lot de changements de valeur

Le POST arrive toutes les quelques secondes. Deux conséquences :
- il est exclu du journal d'audit (`SKIP_PREFIXES`), sinon ~40 000 lignes par
  jour dans production.db ;
- la clé n'est pas relue en base à chaque appel : sa validité est gardée en
  mémoire une minute, et `last_used_at` n'est rafraîchi qu'une fois toutes les
  cinq minutes. Une clé révoquée cesse donc de passer en une minute au plus.

Stockage et garanties de non-écrasement : `app/services/machine_signaux.py`.
"""
import hashlib
import threading
import time
from datetime import datetime
from typing import Any, List, Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from app.core.database import get_db
from app.services import machine_signaux as ms
import logging

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/bridge/machine", tags=["bridge"])

PORTEE = "machine:write"
_CACHE_S = 60
_TOUCHE_S = 300
_cache = {}            # empreinte -> (portées, active, id, expire, dernier_touche)
_verrou = threading.Lock()


def _autoriser(cle: Optional[str]) -> None:
    if not cle:
        raise HTTPException(status_code=401, detail="Clé API manquante (header X-Api-Key).")
    h = hashlib.sha256(cle.encode()).hexdigest()
    maintenant = time.time()
    with _verrou:
        entree = _cache.get(h)
    if entree is None or entree[3] < maintenant:
        with get_db() as conn:
            row = conn.execute(
                "SELECT id, scopes, is_active FROM api_keys WHERE key_hash=? LIMIT 1", (h,)
            ).fetchone()
        if not row:
            with _verrou:
                _cache.pop(h, None)
            raise HTTPException(status_code=401, detail="Clé API invalide.")
        portees = {s.strip() for s in (row["scopes"] or "").split(",")}
        dernier = entree[4] if entree else 0.0
        entree = (portees, bool(row["is_active"]), row["id"], maintenant + _CACHE_S, dernier)
        with _verrou:
            _cache[h] = entree
    portees, active, cle_id, expire, dernier = entree
    if not active:
        raise HTTPException(status_code=403, detail="Clé API révoquée.")
    if PORTEE not in portees:
        raise HTTPException(status_code=403, detail=f"Portée '{PORTEE}' non autorisée pour cette clé.")
    if maintenant - dernier > _TOUCHE_S:
        with _verrou:
            _cache[h] = (portees, active, cle_id, expire, maintenant)
        try:
            with get_db() as conn:
                conn.execute(
                    "UPDATE api_keys SET last_used_at=? WHERE id=?",
                    (datetime.now().strftime("%Y-%m-%dT%H:%M:%S"), cle_id),
                )
                conn.commit()
        except Exception:
            pass


class ValeurIn(BaseModel):
    n: str = Field(..., description="Nom de la variable dans l'automate")
    t: Any = Field(..., description="Horodatage du changement, en ms UTC")
    v: Any = Field(None, description="Valeur : booléen, nombre, texte ou null")


class SignauxIn(BaseModel):
    source_id: int
    collecteur: str = ""
    version: str = ""
    valeurs: List[ValeurIn]
    automate_ok: Optional[bool] = None


@router.get("/config/{source_id}")
def config_collecteur(source_id: int, x_api_key: Optional[str] = Header(default=None)):
    _autoriser(x_api_key)
    with get_db() as conn:
        cfg = ms.config_collecteur(conn, source_id)
    if not cfg:
        raise HTTPException(status_code=404, detail=f"Source {source_id} inconnue.")
    return cfg


@router.post("/signaux")
def recevoir_signaux(body: SignauxIn, x_api_key: Optional[str] = Header(default=None)):
    _autoriser(x_api_key)
    valeurs = [{"n": x.n, "t": x.t, "v": x.v} for x in body.valeurs]
    try:
        with get_db() as conn:
            r = ms.enregistrer_lot(
                conn, body.source_id, valeurs, body.collecteur, body.version,
                automate_ok=body.automate_ok,
            )
            # Arrêts terminés au-delà du seuil : écrits seuls dans la saisie
            # (une fois par minute au plus). Jamais de quoi refuser le lot.
            try:
                from app.services.arrets_detectes import ecrire_auto_source
                ecrire_auto_source(conn, body.source_id)
            except Exception:
                logger.exception("[bridge machine] écriture automatique des arrêts")
            return r
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except PermissionError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=413, detail=str(e))
