"""Serveur MCP MySifa — expose les données de MySifa et du miroir RVGI à Claude.

Transport : Streamable HTTP, forme la plus simple du protocole — un POST
JSON-RPC 2.0 sur `/mcp`, une réponse JSON. Pas de flux SSE, pas de session :
chaque appel se suffit à lui-même, ce qui évite tout état partagé côté serveur
et survit à un redémarrage de l'app.

Authentification, deux chemins qui aboutissent au même endroit :

- **Jeton OAuth** (`Authorization: Bearer`), émis par `app/routers/mcp_oauth.py`.
  C'est le seul que sait présenter un connecteur Claude, et le seul qui nomme un
  utilisateur — le journal des actions y gagne une personne au lieu d'une
  étiquette de clé.
- **Clé API** (table `api_keys`, portée `mcp:read`), en `X-Api-Key` ou en
  `Authorization: Bearer`. Conservée pour les intégrations maison.

Lecture seule de bout en bout : les connexions SQLite sont ouvertes en `mode=ro`
(cf. `app/services/mcp_data.py`), aucun outil n'écrit quoi que ce soit.
"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime
from typing import Any, Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from config import APP_VERSION
from app.core.database import get_db
from app.services.audit_service import log_action
from app.services import mcp_data
from app.services import mcp_metier

router = APIRouter(tags=["mcp"])
logger = logging.getLogger("mysifa.mcp")

SCOPE_MCP = "mcp:read"
VERSIONS_SUPPORTEES = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
VERSION_DEFAUT = "2025-06-18"

# ── Instructions du serveur ──────────────────────────────────────────────────
# Envoyées au client à l'`initialize`. Elles portent les règles de lecture qui
# ont coûté le plus cher à établir : sans elles, un agent refait les mêmes
# erreurs d'interprétation sur RVGI à chaque session.

INSTRUCTIONS = """Accès en lecture seule aux données de production de MySifa (SIFA, fabricant d'étiquettes).

Quatre bases :
- `mysifa` : la base applicative — dossiers de production, saisies opérateurs, arrêts,
  planning machine, stock et matières, expéditions, qualité, maintenance.
- `rvgi` : miroir en lecture seule de l'ERP RVGI — commandes, factures, livraisons,
  articles, tiers. Le sens d'écriture est unique : RVGI est la source, MySifa lit.
- `machine` : données des automates — `evenements` (arrêts, alarmes et trous
  détectés, debut_ms/fin_ms), `qualifications` (cause donnée à un arrêt),
  `declarations` (arrivée, départ, dossier déclarés en direct), `courant`.
- `machine_bruts` : relevés bruts, table `signaux` (variable_id, ts_ms, valeur),
  une ligne par changement de valeur, 90 jours. Toujours filtrer sur
  `variable_id` ET une plage de `ts_ms` : la table compte des millions de lignes.

Données machine : `ts_ms` est en millisecondes UTC
(`datetime(ts_ms/1000, 'unixepoch')` donne l'heure UTC ; Paris = +1 h l'hiver,
+2 h l'été). Les noms des variables, leur rôle (vitesse, compteur, alarme…) et
la machine sont dans `mysifa` : `machine_variables` et `machine_sources`.
Une jointure entre bases est impossible : lire les identifiants d'abord.
Les saisies des conducteurs (`production_data` dans `mysifa`) restent le repère
numéro 1 ; les données machine servent à les compléter, pas à les remplacer.

Méthode. Un temps ou un métrage se demande à `mysifa_metric`, jamais en SQL :
ces chiffres sont calculés par le code des écrans, et les recalculer produit un
troisième chiffre pour le même dossier. Un identifiant approximatif passe par
`mysifa_resolve` avant tout le reste. Pour le reste, `mysifa_schema` sur la base
et le sujet visés, puis le SQL — et ne devine jamais un nom de colonne, la
structure est irrégulière, surtout côté RVGI.

Règles de lecture RVGI, établies à l'usage et non négociables :
- Ne prendre que les lignes `corbeille = 0` : RVGI ne supprime pas, il marque.
- Le montant d'une ligne se LIT dans sa colonne de total HT (`htn`), il ne se
  reconstruit pas. `net` vaut 1,00 partout (drapeau, pas montant). `pun` ne se
  rapporte pas à la même unité d'une table à l'autre.
- Sur un écran de lignes de document, la jointure vers l'entête est OBLIGATOIRE
  (INNER JOIN) : l'export filtre table par table, donc une pièce mise à la
  corbeille laisse ses lignes orphelines dans le miroir.
- Les dates portent une heure (« 2026-08-26 09:12 ») : tout regroupement ou toute
  comparaison par jour doit tronquer à 10 caractères (`substr(date,1,10)`).
- `code1`, `code2`, `code3` sont stockées en TEXTE dans toutes les tables :
  `code1 > 0` est toujours vrai en SQLite. Tester sur la chaîne.
- Ordre de grandeur de contrôle : le chiffre d'affaires annuel de SIFA se situe
  entre 2 et 20 M€. Un total hors de cette plage est un bug de calcul, pas une
  découverte.

Règle de lecture MySifa :
- La saisie des opérateurs est le repère numéro 1. Tout chiffre de temps ou de
  quantité de production doit s'y aligner ; deux écrans ne donnent jamais deux
  chiffres pour le même dossier.

Hors périmètre, et les outils le refuseront : messagerie interne, calendrier
personnel, RH et paie, mots de passe, jetons et clés. Ce n'est pas un oubli."""


# ── Authentification ─────────────────────────────────────────────────────────

def _cle_brute(request: Request) -> Optional[str]:
    cle = request.headers.get("x-api-key")
    if cle:
        return cle.strip()
    autorisation = request.headers.get("authorization") or ""
    if autorisation.lower().startswith("bearer "):
        return autorisation[7:].strip()
    return None


def _url_metadonnees(request: Request) -> str:
    """Import differe : `mcp_oauth` importe SCOPE_MCP d'ici, l'inverse au
    chargement ferait une boucle."""
    from app.routers.mcp_oauth import base_publique
    return f"{base_publique(request)}/.well-known/oauth-protected-resource"


def _refus(request: Request, statut: int, code: str, message: str) -> JSONResponse:
    """Refus normalisé RFC 6750.

    Le `401` porte l'en-tête qui désigne les métadonnées de la ressource : c'est
    exactement ce signal qui envoie le client vers `/oauth/register` puis vers
    l'écran de consentement. Il avait été remplacé par un `403` en juin 2026,
    quand ces métadonnées n'existaient pas encore et que le client partait en
    découverte pour échouer sur un 404 — « impossible de s'inscrire auprès du
    service de connexion ». La bonne correction n'était pas de taire le signal
    mais de servir ce qu'il annonce. Le `403` reste pour le seul cas où il n'y a
    rien à négocier : un appelant authentifié dont la portée est insuffisante.
    """
    entete = (f'Bearer realm="MySifa MCP", error="{code}", '
              f'resource_metadata="{_url_metadonnees(request)}"')
    return _json({"error": code, "error_description": message}, statut,
                 {"WWW-Authenticate": entete})


def _authentifier(request: Request) -> tuple[Optional[JSONResponse], Optional[str]]:
    """Renvoie (refus, nom de l'appelant). Le refus est None si l'accès passe."""
    brute = _cle_brute(request)
    if not brute:
        return _refus(request, 401, "invalid_request",
                      "Jeton OAuth ou clé API requis."), None

    # 1. Jeton OAuth — le chemin des connecteurs.
    from app.routers.mcp_oauth import utilisateur_du_jeton
    try:
        jeton = utilisateur_du_jeton(brute)
    except Exception:
        logger.exception("MCP : résolution du jeton OAuth impossible")
        jeton = None
    if jeton:
        portees = [s.strip() for s in (jeton.get("scope") or "").split(",")]
        if SCOPE_MCP not in portees:
            return _refus(request, 403, "insufficient_scope",
                          f"Ce jeton n'a pas la portée « {SCOPE_MCP} »."), None
        return None, jeton.get("user_email") or f"utilisateur #{jeton.get('user_id')}"

    # 2. Clé API — les intégrations maison.
    empreinte = hashlib.sha256(brute.encode()).hexdigest()
    with get_db() as conn:
        row = conn.execute(
            "SELECT id, name, scopes, is_active FROM api_keys WHERE key_hash=? LIMIT 1",
            (empreinte,),
        ).fetchone()
        if not row or not row["is_active"]:
            return _refus(request, 401, "invalid_token",
                          "Jeton ou clé invalide, expiré ou révoqué."), None
        portees = [s.strip() for s in (row["scopes"] or "").split(",")]
        if SCOPE_MCP not in portees:
            return _refus(request, 403, "insufficient_scope",
                          f"Cette clé n'a pas la portée « {SCOPE_MCP} »."), None
        try:
            conn.execute(
                "UPDATE api_keys SET last_used_at=? WHERE id=?",
                (datetime.now().strftime("%Y-%m-%dT%H:%M:%S"), row["id"]),
            )
            conn.commit()
        except Exception:
            pass
        nom_cle = row["name"]
    return None, nom_cle


# ── Catalogue d'outils ───────────────────────────────────────────────────────

_BASES = list(mcp_data.BASES.keys())

OUTILS: list[dict[str, Any]] = [
    {
        "name": "mysifa_bases",
        "title": "Bases disponibles",
        "description": "Liste les bases interrogeables (mysifa, rvgi, machine, machine_bruts) avec leur taille, "
                       "leur nombre de tables et ce qu'elles contiennent. À appeler en "
                       "premier si tu ne sais pas encore où chercher.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "mysifa_schema",
        "title": "Schéma des tables",
        "description": "Tables d'une base avec leur nombre de lignes et leurs colonnes. "
                       "Utilise `filtre` pour ne ramener que les tables dont le nom "
                       "contient un mot (« dossier », « stock », « expe », « vte »…) : "
                       "sans filtre, la réponse est très longue.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "base": {"type": "string", "enum": _BASES, "description": "Base à inspecter."},
                "filtre": {"type": "string", "description": "Sous-chaîne du nom de table."},
                "avec_colonnes": {
                    "type": "boolean",
                    "default": True,
                    "description": "Mettre à false pour n'obtenir que la liste des tables.",
                },
            },
            "required": ["base"],
            "additionalProperties": False,
        },
    },
    {
        "name": "mysifa_sql",
        "title": "Requête SQL (lecture seule)",
        "description": "Exécute une requête SELECT (ou WITH … SELECT) sur une base. "
                       "SQLite. Une seule requête, sans point-virgule. Le résultat est "
                       "borné : au-delà de la limite, la réponse indique `tronque: true` "
                       "— affine le filtre plutôt que de remonter la limite.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "base": {"type": "string", "enum": _BASES},
                "sql": {"type": "string", "description": "Requête SELECT SQLite."},
                "limite": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": mcp_data.LIMITE_MAX,
                    "default": mcp_data.LIMITE_DEFAUT,
                },
            },
            "required": ["base", "sql"],
            "additionalProperties": False,
        },
    },
    {
        "name": "mysifa_apercu_table",
        "title": "Aperçu d'une table",
        "description": "Premières lignes d'une table, pour voir à quoi ressemblent "
                       "réellement les valeurs avant d'écrire une requête.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "base": {"type": "string", "enum": _BASES},
                "table": {"type": "string"},
                "limite": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
            },
            "required": ["base", "table"],
            "additionalProperties": False,
        },
    },
    {
        "name": "mysifa_metric",
        "title": "Les chiffres qui font foi",
        "description": "Métrage, temps de calage / production / arrêt, vitesse et cadence — "
                       "pour un dossier, ou pour une période et une machine. Ces chiffres "
                       "sont calculés par le code des écrans MySifa, jamais recalculés ici : "
                       "utilise CET outil plutôt que du SQL dès qu'il s'agit d'un temps ou "
                       "d'un métrage, sinon tu produiras un troisième chiffre pour le même "
                       "dossier. Sans dates, la période est la dernière journée réellement "
                       "travaillée — pas la veille calendaire.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "dossier": {"type": "string", "description": "Numéro de dossier exact. Si absent, on raisonne par période."},
                "du": {"type": "string", "description": "Début de période, AAAA-MM-JJ."},
                "au": {"type": "string", "description": "Fin de période, AAAA-MM-JJ."},
                "machine": {"type": "string", "description": "Nom de machine ; vide = toutes."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "mysifa_dossier",
        "title": "Un dossier d'un bloc",
        "description": "Tout ce qu'un dossier de production a produit comme information : "
                       "saisies et intervalles, temps par catégorie, métrage, seuils d'arrêt "
                       "franchis, non-conformités, info prod, commentaires et notes, repères "
                       "de la référence, points de vigilance. Une réponse au lieu de six "
                       "requêtes. Si le numéro est inexact, l'erreur propose les dossiers proches.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "no_dossier": {"type": "string", "description": "Numéro de dossier tel qu'il est saisi."},
            },
            "required": ["no_dossier"],
            "additionalProperties": False,
        },
    },
    {
        "name": "mysifa_resolve",
        "title": "Retrouver l'identifiant exact",
        "description": "Un numéro de dossier chez SIFA n'est pas un identifiant propre : "
                       "« 9932236 (marché 747) », « Reliquat 9932250 + Stock », "
                       "« 9932219 à 9932290 ». Donne un fragment — un numéro partiel, un nom "
                       "de client, un nom de machine — et récupère la forme exacte avant "
                       "d'écrire une requête. À appeler AVANT mysifa_dossier ou mysifa_sql "
                       "quand l'identifiant vient de l'utilisateur.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "terme": {"type": "string", "description": "Fragment recherché, 2 caractères minimum."},
                "genre": {
                    "type": "string",
                    "enum": ["auto", "dossier", "machine", "produit"],
                    "default": "auto",
                },
            },
            "required": ["terme"],
            "additionalProperties": False,
        },
    },
    {
        "name": "mysifa_anomalies",
        "title": "Ce qui est incomplet",
        "description": "Les trous d'une période, dossier par dossier : clôture sans info prod, "
                       "seuil d'arrêt franchi sans explication, saisie restée ouverte d'un jour "
                       "à l'autre, métrage non calculable faute de compteur de début, part "
                       "d'arrêts au-delà de 30 %. C'est ce qui est INCOMPLET, pas ce qui est "
                       "mauvais. Sans dates, la dernière journée réellement travaillée.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "du": {"type": "string", "description": "AAAA-MM-JJ."},
                "au": {"type": "string", "description": "AAAA-MM-JJ."},
                "machine": {"type": "string"},
                "limite": {"type": "integer", "minimum": 1, "maximum": 200, "default": 50},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "mysifa_ecarts",
        "title": "Écarts de cohérence",
        "description": "Ce qui ne colle pas entre deux sources, relevé toutes les 30 minutes par les "
                       "contrôleurs de cohérence : BL RVGI sans départ MyExpé, article livré sans "
                       "sortie de stock, quantité produite loin de l'OF, OF différent de sa fiche "
                       "technique, dossier en retard sur sa livraison, saisie restée ouverte… "
                       "Chaque écart porte ses chiffres (`detail`, `donnees`). Pour expliquer un "
                       "écart, croiser ensuite avec mysifa_dossier, mysifa_sql ou les écrans. "
                       "Par défaut : les écarts ouverts, les plus graves d'abord.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "famille": {"type": "string", "enum": ["prod", "flux", "documents"],
                            "description": "prod = production et planning ; flux = BL RVGI, départs, "
                                           "sorties de stock ; documents = OF, fiches techniques."},
                "statut": {"type": "string", "enum": ["ouvert", "explique", "resolu", "tous"],
                           "default": "ouvert"},
                "objet": {"type": "string",
                          "description": "Fragment d'un dossier, d'un BL ou d'une référence article."},
                "limite": {"type": "integer", "minimum": 1, "maximum": 300, "default": 100},
            },
            "additionalProperties": False,
        },
    },
]


def _executer_outil(nom: str, args: dict[str, Any]) -> Any:
    if nom == "mysifa_bases":
        return {"bases": mcp_data.inventaire_bases()}
    if nom == "mysifa_schema":
        return mcp_data.schema(
            args.get("base", ""),
            args.get("filtre"),
            bool(args.get("avec_colonnes", True)),
        )
    if nom == "mysifa_sql":
        return mcp_data.executer_select(
            args.get("base", ""),
            args.get("sql", ""),
            int(args.get("limite") or mcp_data.LIMITE_DEFAUT),
        )
    if nom == "mysifa_apercu_table":
        return mcp_data.apercu_table(
            args.get("base", ""),
            args.get("table", ""),
            int(args.get("limite") or 20),
        )
    if nom == "mysifa_metric":
        return mcp_metier.metric(
            args.get("dossier"), args.get("du"), args.get("au"), args.get("machine"),
        )
    if nom == "mysifa_dossier":
        return mcp_metier.dossier(args.get("no_dossier", ""))
    if nom == "mysifa_resolve":
        return mcp_metier.resolve(args.get("terme", ""), args.get("genre", "auto"))
    if nom == "mysifa_anomalies":
        return mcp_metier.anomalies(
            args.get("du"), args.get("au"), args.get("machine"),
            int(args.get("limite") or 50),
        )
    if nom == "mysifa_ecarts":
        return mcp_metier.ecarts(
            args.get("famille"), args.get("statut") or "ouvert", args.get("objet"),
            int(args.get("limite") or 100),
        )
    raise mcp_data.ErreurMCP(f"Outil inconnu : « {nom} ».")


# ── JSON-RPC ─────────────────────────────────────────────────────────────────

# PowerShell 5.1 (et quelques autres clients) decodent en Latin-1 quand le
# charset n'est pas annonce : les accents partent en charabia. On l'annonce.
JSON_UTF8 = "application/json; charset=utf-8"


def _json(contenu: Any, status_code: int = 200, headers: Optional[dict] = None) -> JSONResponse:
    return JSONResponse(contenu, status_code=status_code, headers=headers, media_type=JSON_UTF8)


def _resultat(rid: Any, valeur: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": rid, "result": valeur}


def _erreur(rid: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


def _texte(valeur: Any) -> dict[str, Any]:
    return {
        "content": [
            {"type": "text", "text": json.dumps(valeur, ensure_ascii=False, indent=1, default=str)}
        ],
        "isError": False,
    }


def _journaliser(nom_cle: Optional[str], outil: str, args: dict[str, Any],
                 echec: bool, request: Any = None) -> None:
    """Trace un appel d'outil dans le journal des actions.

    Le transport lui-meme est dans SKIP_PREFIXES : sans cet appel, une lecture
    de la base de production par un agent externe ne laisserait aucune trace.
    On ecrit ce qui a du sens — quel outil, sur quelle base, quelle requete —
    et rien du resultat.
    """
    detail: dict[str, Any] = {"outil": outil}
    for cle in ("base", "table", "filtre", "limite"):
        if args.get(cle) is not None:
            detail[cle] = args[cle]
    sql = args.get("sql")
    if sql:
        detail["sql"] = str(sql)[:1000]
    if echec:
        detail["echec"] = True
    log_action(
        user={"nom": f"Clé MCP · {nom_cle or 'inconnue'}", "role": "mcp"},
        action="SEARCH",
        module="mcp",
        objet=f"{outil} · {args.get('base') or '—'}",
        detail=detail,
        request=request,
    )


def _traiter(message: dict[str, Any], nom_cle: Optional[str] = None,
             request: Any = None) -> Optional[dict[str, Any]]:
    """Traite un message JSON-RPC. Renvoie None pour une notification."""
    methode = message.get("method") or ""
    rid = message.get("id")
    params = message.get("params") or {}
    notification = "id" not in message

    if methode == "initialize":
        demandee = (params.get("protocolVersion") or "").strip()
        version = demandee if demandee in VERSIONS_SUPPORTEES else VERSION_DEFAUT
        return _resultat(rid, {
            "protocolVersion": version,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "mysifa", "title": "MySifa", "version": str(APP_VERSION)},
            "instructions": INSTRUCTIONS,
        })

    if methode.startswith("notifications/"):
        return None

    if methode == "ping":
        return _resultat(rid, {})

    if methode == "tools/list":
        return _resultat(rid, {"tools": OUTILS})

    if methode == "tools/call":
        nom = params.get("name") or ""
        args = params.get("arguments") or {}
        try:
            valeur = _executer_outil(nom, args)
        except mcp_data.ErreurMCP as e:
            # Erreur métier : elle remonte comme resultat d'outil en erreur, pas
            # comme erreur de protocole — le modele doit pouvoir la lire et corriger.
            _journaliser(nom_cle, nom, args, True, request)
            return _resultat(rid, {
                "content": [{"type": "text", "text": str(e)}],
                "isError": True,
            })
        except Exception:
            logger.exception("MCP — echec de l'outil %s", nom)
            _journaliser(nom_cle, nom, args, True, request)
            return _resultat(rid, {
                "content": [{"type": "text", "text": "Erreur interne pendant l'exécution de l'outil."}],
                "isError": True,
            })
        _journaliser(nom_cle, nom, args, False, request)
        return _resultat(rid, _texte(valeur))

    if notification:
        return None
    return _erreur(rid, -32601, f"Méthode inconnue : {methode}")


# ── Endpoint ─────────────────────────────────────────────────────────────────

@router.post("/mcp")
async def mcp_endpoint(request: Request):
    refus, nom_cle = _authentifier(request)
    if refus is not None:
        return refus

    try:
        corps = await request.json()
    except Exception:
        return _json(_erreur(None, -32700, "JSON invalide."), 400)

    if isinstance(corps, list):
        reponses = [
            r for r in (_traiter(m, nom_cle, request) for m in corps if isinstance(m, dict)) if r
        ]
        if not reponses:
            return Response(status_code=202)
        return _json(reponses)

    if not isinstance(corps, dict):
        return _json(_erreur(None, -32600, "Requête JSON-RPC invalide."), 400)

    reponse = _traiter(corps, nom_cle, request)
    if reponse is None:
        return Response(status_code=202)
    return _json(reponse)


@router.delete("/mcp")
async def mcp_fin_session():
    """Pas de session à fermer : le serveur est sans état."""
    return Response(status_code=204)
