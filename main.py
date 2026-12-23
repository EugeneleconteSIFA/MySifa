"""
MyProd by SIFA — v0.5.0
"""
import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager

import re

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from config import APP_TITLE, APP_VERSION, HOST, PORT, BASE_DIR, ENV_NAME, IS_STAGING, UPLOADS_ROOT, SLOW_REQUEST_MS, ERP2_HOSTS, ERP2_PREFIXE, COOKIE_NAME, KERNSE_THEME
from app.core.audit_middleware import AuditMiddleware
from app.core.requete_courante import RequeteCouranteMiddleware
from app.web.html import render_frontend_html
from app.core.noindex import CHEMINS_PUBLICS, NoindexMiddleware

from routers.auth       import router as auth_router
from routers.imports    import router as router_imports
from routers.filters    import router as router_filters
from routers.historique import router as router_historique
from routers.production import router as router_production
from routers.stats      import router as router_stats
from routers.dossiers   import router as router_dossiers
from routers.saisies    import router as router_saisies
from routers.rentabilite import router as router_rentabilite
from app.routers.matiere_prix import router as router_matiere_prix
from routers.planning import router as planning_router
from routers.stock import router as router_stock
from app.routers.reconciliation import router as reconciliation_router
from routers.support import router as support_router
from app.routers.messages import router as messages_router
from app.routers.compta import router as compta_router
from app.web.planning_page import router as planning_page_router
from app.web.prod_page import router as prod_page_router
from app.web.stock_page import router as stock_page_router
from app.web.salle_encre_page import router as salle_encre_page_router
from app.web.compta_page import router as compta_page_router
from app.web.myrh_page import router as myrh_page_router
from app.web.expe_page import router as expe_page_router
from app.web.devis_page import router as devis_page_router
from app.routers.expe_departs import router as expe_departs_router
from app.routers.expe_pilotage import router as expe_pilotage_router
from app.routers.expe_emails import router as expe_emails_router
from app.routers.expe_carburant import router as expe_carburant_router
from app.routers.expe_tarifs import router as expe_tarifs_router
from app.routers.settings import router as settings_api_router
from app.routers.coherence import router as coherence_router
from app.routers.settings_accueil import router as settings_accueil_router
from app.routers.prod_ecarts import router as prod_ecarts_router
from app.routers.clients import router as clients_api_router
from app.web.settings_page import router as settings_page_router
from app.routers.fabrication import router as fabrication_api_router
from app.routers.fab_relais import router as fab_relais_router
from app.routers.arret_seuils import router as arret_seuils_router
from app.routers.encres import router as encres_router
# Traceur de traçabilité FSC (MyProd → Traçabilité → Traceur) : reconstitue la
# chaîne bobine → dossier → stock → expédition dans les deux sens.
from app.routers.traca import router as traca_api_router
from app.routers.fsc_negoce import router as fsc_negoce_router
from app.routers.of_import import router as of_import_router
from app.routers.of_doublons import router as of_doublons_router
from app.routers.of_planning import router as of_planning_router
from app.routers.produits_memoire import router as produits_memoire_router
from app.web.fabrication_page import router as fabrication_page_router
from app.routers.planning_rh import router as planning_rh_api_router
from app.routers.planning_rh_demandes import router as planning_rh_demandes_router
from app.routers.planning_rh_outils import router as planning_rh_outils_router
from app.routers.planning_rh_fermetures import router as planning_rh_fermetures_router
from app.routers.planning_rh_heures import router as planning_rh_heures_router
from app.web.planning_rh_page import router as planning_rh_page_router
from app.routers.paie import router as paie_api_router
from app.routers.rh_outil import router as rh_outil_api_router
from app.routers.rh_outil_contrat import router as rh_outil_contrat_api_router
from app.routers.rh_outil_comptes import router as rh_outil_comptes_api_router
from app.routers.rh_outil_formations import router as rh_outil_formations_api_router
from app.routers.rh_outil_pieces import router as rh_outil_pieces_api_router
from app.routers.rh_outil_postes import router as rh_outil_postes_api_router
from app.web.paie_page import router as paie_page_router
from app.routers.widget_router import router as widget_router
from app.routers.db_viewer import router as db_viewer_api_router
from app.web.db_viewer_page import router as db_viewer_page_router
from app.routers.diagnostic import router as diagnostic_api_router
from app.web.profil_page import router as profil_page_router
from app.web.website_page import router as website_page_router
from app.web.messages_page import router as messages_page_router
from app.routers.calendrier import router as calendrier_api_router
from app.web.calendrier_page import router as calendrier_page_router
from app.routers.ai import router as ai_router
from app.routers.translate import router as translate_router
from app.routers.chat import router as chat_router
from app.routers.alerts import router as alerts_router
from app.routers.perf import router as perf_router
from app.routers.portail import router as portail_router
from app.routers.notes_outils import router as notes_outils_router
from app.routers.notes_fichiers import router as notes_fichiers_router
from app.routers.postit import router as postit_router
from app.routers.accueil_widgets import router as accueil_widgets_router
from app.routers.ao import router as ao_router
from app.routers.ao_prospects import router as ao_prospects_router
from app.routers.ao_portail import router_api as ao_portail_api_router
from app.routers.ao_portail import router_html as ao_portail_html_router
from app.routers.expe_portail import router_api as expe_portail_api_router
from app.routers.expe_portail import router_html as expe_portail_html_router
from app.web.ao_page import router as ao_page_router
from app.routers.pricing import router as pricing_router
from app.routers.pricing_fiches import router as pricing_fiches_router
from app.web.pricing_page import router as pricing_page_router
from app.routers.api_bridge import router as bridge_router
from app.routers.machine_signaux import router as machine_signaux_router
from app.routers.machine_direct import router as machine_direct_router
from app.routers.bat import router as bat_api_router
from app.web.bat_page import router as bat_page_router
from app.routers.qualite import router as qualite_api_router
from app.routers.qualite_ged import router as qualite_ged_router
from app.routers.qualite_ged_lot import router as qualite_ged_lot_router
from app.routers.qualite_fsc import router as qualite_fsc_router
from app.routers.qualite_eudr import router as qualite_eudr_router
from app.routers.qualite_formulaires import router as qualite_formulaires_router
from app.routers.maintenance_alertes_ia import router as maintenance_alertes_ia_router
# Aide machine : onglet de la Saisie Production (documentation, diagnostic IA, fiches).
from app.routers.aide_machine import router as aide_machine_router
from app.routers.maintenance_alertes_stats import router as maintenance_alertes_stats_router
# Contrôle produit : panneau fixe de la saisie prod (échéance, historique).
from app.routers.controle_produit import router as controle_produit_router
from app.routers.poids_colle import router as poids_colle_router
from app.routers.portail_espace import router_api as portail_espace_api_router
from app.routers.portail_espace import router_html as portail_espace_html_router
from app.routers.qualite_eudr import router_api as eudr_portail_api_router
from app.routers.qualite_eudr import router_html as eudr_portail_html_router
from app.web.qualite_page import router as qualite_page_router
from app.web.tools_page import router as tools_page_router
from app.routers.tools_convertir import router as tools_convertir_router
from app.routers.tools_cartons import router as tools_cartons_router
from app.routers.tools_parapheur import router as tools_parapheur_router
from app.routers.tools_parapheur import router_espace as tools_parapheur_espace_router
from app.routers.tools_pdf_ia import router as tools_pdf_ia_router
from app.routers.tools_pdf import router as tools_pdf_router
from app.routers.tools_image import router as tools_image_router
from app.routers.pwa import router as pwa_router
from app.routers.push import router as push_router
from app.routers.notifications import router as notifications_router
from app.web.maintenance_page import router as maintenance_page_router
from app.routers.maintenance_events import router as maintenance_events_router
from app.routers.rapports_prod import router as rapports_prod_api_router
from app.routers.reunions_ecoute import router as reunions_ecoute_router
from app.routers.reunions import router as reunions_api_router
from app.web.reunions_page import router as reunions_page_router
from app.web.notes_page import router as notes_page_router
from app.routers.coffre import router as coffre_api_router
from app.routers.rh_coffre import router as rh_coffre_api_router
from app.web.coffre_page import router as coffre_page_router
from app.web.rh_coffre_page import router as rh_coffre_page_router
from app.routers.learning import router as learning_api_router
from app.routers.guides import router as guides_api_router
from app.web.learning_page import router as learning_page_router
from app.routers.print import router as print_router
from app.routers.print_specifiques import router as print_specifiques_router
from app.routers.etiq_impression import router as etiq_impression_router
from app.routers.etiq_atelier import router as etiq_atelier_router
from app.routers.etiq_avance import router as etiq_avance_router
from app.routers.besoins_matieres import router as besoins_matieres_router
from app.routers.planning_stock_matiere import router as planning_stock_matiere_router
from app.routers.planning_typologies import router as planning_typologies_router
from app.routers.taches import router as taches_api_router
from app.web.taches_page import router as taches_page_router
# ERP : lecture seule du miroir RVGI (data/erp_mirror.db), superadmin.
from app.routers.erp import router as erp_api_router
# Rattachement : relier un dossier de fabrication ou un départ aux pièces de RVGI.
from app.routers.rvgi import router as rvgi_api_router
# Comparaison des stocks : RVGI face a MySifa, avec historique des ecarts.
from app.routers.stock_compare import router as stock_compare_router
from app.routers.stock_ecarts_rvgi import router as stock_ecarts_rvgi_router
from app.routers.stock_taches import router as stock_taches_router
from app.routers.salle_encre import router as salle_encre_router
from app.routers.mp_variantes import router as mp_variantes_router
from app.routers.bobines_montees import router as bobines_montees_router
from app.routers.changement_laize import router as changement_laize_router
from app.routers.outils import router as outils_router
from app.routers.rvgi_tiers import router as rvgi_tiers_router
from app.routers.mcp_server import router as mcp_router
from app.web.mcp_page import router as mcp_page_router
from app.routers.mcp_oauth import router as mcp_oauth_router
from app.web.erp_page import router as erp_page_router
from app.routers.adv import router as adv_api_router
from app.web.adv_page import router as adv_page_router
from app.web.erp2 import router as erp2_page_router
from app.routers.erp2_api import router as erp2_api_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup / shutdown — remplace @app.on_event('startup') (déprécié)."""
    print(f"[MySifa] Boot — ENV_NAME={ENV_NAME} version={APP_VERSION} port={PORT}")

    # Remontee des erreurs. Sans SENTRY_DSN, ne fait rien et n'importe rien.
    try:
        from config import SENTRY_DSN
        from app.core.monitoring import init_monitoring

        if init_monitoring(app, SENTRY_DSN, ENV_NAME, APP_VERSION):
            print("[MySifa] Monitoring des erreurs actif.")
    except Exception as e:
        print(f"[MySifa] Monitoring non initialise ({e}) — sans effet sur le reste.")

    # Mode écoute des réunions : sur les DEUX instances. Une réunion enregistrée
    # depuis v1 doit y être transcrite ; le verrou commun empêche deux
    # transcriptions de se disputer le CPU.
    _ecoutes_task = asyncio.create_task(_boucle_ecoutes())

    # Reprises de données longues (migrations EN_FOND) : après le démarrage,
    # dans un thread, pour que l'application réponde tout de suite. Voir
    # app/core/migrations/__init__.py.
    def _migrations_en_fond():
        try:
            from app.core.database import get_db
            from app.core.migrations import appliquer_migrations_en_fond

            with get_db() as _c:
                for _nom in appliquer_migrations_en_fond(_c):
                    print(f"[MySifa] migration {_nom} appliquée (en fond).", flush=True)
        except Exception as e:
            print(f"[MySifa] migrations en fond interrompues ({type(e).__name__}: {e})", flush=True)

    from config import MIGRATIONS_DISABLED as _migrations_off

    if not _migrations_off:
        import threading as _threading
        _threading.Thread(target=_migrations_en_fond, name="migrations-en-fond", daemon=True).start()
    # v1 (staging) partage la DB avec la prod : aucune écriture au boot.
    # Les seeds (emplacements_plan, chat channels) sont la responsabilité exclusive de v2.
    if IS_STAGING:
        print("[MySifa] Staging v1 : seeds de boot ignorés (DB partagée avec prod).")
        try:
            yield
        finally:
            _ecoutes_task.cancel()
        return
    try:
        from app.core.database import get_db, sync_emplacements_plan_from_csv

        with get_db() as _conn:
            _count = _conn.execute("SELECT COUNT(*) FROM emplacements_plan").fetchone()[0]
        if _count == 0:
            n = sync_emplacements_plan_from_csv()
            print(f"[MySifa] emplacements_plan : {n} code(s) depuis CSV (seed initial)")
        else:
            print(f"[MySifa] emplacements_plan : {_count} code(s) en base — import CSV ignoré")
    except Exception as e:
        print(f"[MySifa] emplacements_plan : import CSV ignoré ({e})")
    try:
        from app.routers.chat import seed_default_channels_on_startup

        seed_default_channels_on_startup()
    except Exception as e:
        print(f"[MySifa] chat seed ignoré ({e})")
    # Push des notifications par service : prod uniquement (le return staging
    # ci-dessus garantit qu'un même événement ne part pas deux fois).
    _notif_task = asyncio.create_task(_boucle_push_notifications())
    # Relevés des indicateurs d'accueil : prod uniquement. v1 reçoit chaque
    # nuit la base de prod, relevés compris.
    _releves_task = asyncio.create_task(_boucle_releves_accueil())
    _memo_task = asyncio.create_task(_boucle_memo_expedition())
    _emails_task = asyncio.create_task(_boucle_emails_commandes())
    _cloture_task = asyncio.create_task(_boucle_cloture_fin_prevue())
    _coherence_task = asyncio.create_task(_boucle_coherence())
    _parapheur_task = asyncio.create_task(_boucle_parapheur())
    _taches_stock_task = asyncio.create_task(_boucle_taches_stock())
    try:
        yield
    finally:
        _notif_task.cancel()
        _releves_task.cancel()
        _memo_task.cancel()
        _emails_task.cancel()
        _cloture_task.cancel()
        _coherence_task.cancel()
        _parapheur_task.cancel()
        _taches_stock_task.cancel()
        _ecoutes_task.cancel()


async def _boucle_ecoutes():
    """Chaque minute, s'il y a une écoute à traiter, lance
    tools/transcription_worker.py dans un processus à part, en nice 19 : la
    transcription prend un cœur pendant la durée de la réunion et ne doit
    jamais tourner dans ce processus. Le worker sort aussitôt (code 75) si une
    autre instance transcrit déjà."""
    import sys
    from app.core.database import get_db as _get_db
    from app.services import reunion_ecoute as _ec
    from config import ECOUTE_SILENCE_MIN

    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "transcription_worker.py")
    await asyncio.sleep(90)
    dernier_passage = 0.0
    while True:
        try:
            def _attente() -> bool:
                with _get_db() as conn:
                    return _ec.travail_en_attente(conn, ECOUTE_SILENCE_MIN)
            # Un passage par heure même sans travail : c'est lui qui purge.
            if await asyncio.to_thread(_attente) or time.monotonic() - dernier_passage > 3600:
                dernier_passage = time.monotonic()
                proc = await asyncio.create_subprocess_exec(
                    "nice", "-n", "19", sys.executable, script,
                    cwd=os.path.dirname(os.path.dirname(script)))
                await proc.wait()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[MySifa] écoute : boucle en échec ({e})")
        await asyncio.sleep(60)


async def _boucle_releves_accueil():
    """Toutes les 30 minutes, photographie les indicateurs d'accueil qui n'ont
    pas d'historique (app/services/accueil_releves.py)."""
    from app.core.database import get_db as _get_db
    from app.services import accueil_releves as _releves

    await asyncio.sleep(120)
    while True:
        try:
            n = await asyncio.to_thread(_releves.tour, _get_db)
            print(f"[MySifa] relevés d'accueil : {n} écrit(s)")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[MySifa] relevés d'accueil : tour en échec ({e})")
        await asyncio.sleep(1800)


async def _boucle_push_notifications():
    """Toutes les 5 minutes, pousse les nouveautés des notifications dont
    le push est activé dans Paramètres › Notifications."""
    from app.core.database import get_db as _get_db
    from app.routers.push import send_push_safe
    from app.services import notifications as _notifs
    from services.auth_service import user_has_app_access

    await asyncio.sleep(60)
    while True:
        try:
            n = await asyncio.to_thread(
                _notifs.tour_de_push, _get_db, send_push_safe, user_has_app_access)
            if n:
                print(f"[MySifa] notifications : {n} push envoyé(s)")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[MySifa] notifications : tour de push en échec ({e})")
        await asyncio.sleep(300)



async def _boucle_memo_expedition():
    """Chaque minute, envoie le mémo expédition du matin s'il est dû
    (heure et destinataires réglés dans MyExpé › Pilotage)."""
    from app.core.database import get_db as _get_db
    from app.services import expe_memo as _memo

    await asyncio.sleep(90)
    while True:
        try:
            res = await asyncio.to_thread(_memo.tour_automatique, _get_db)
            if res:
                print(f"[MySifa] mémo expédition : envoyé={res['envoye']} · {res['sujet']}")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[MySifa] mémo expédition : tour en échec ({e})")
        await asyncio.sleep(60)


async def _boucle_cloture_fin_prevue():
    """Toutes les 15 minutes, clot et destocke les dossiers des postes sans
    saisie de production (case « Cloture a la fin prevue » des machines)
    dont la fin prevue au planning est passee."""
    from app.core.database import get_db as _get_db
    from app.routers.besoins_matieres import tour_cloture_fin_prevue

    await asyncio.sleep(150)
    while True:
        try:
            res = await asyncio.to_thread(tour_cloture_fin_prevue, _get_db)
            if res.get("clos"):
                print(f"[MySifa] clôture à la fin prévue : {len(res['clos'])} dossier(s) clos, "
                      f"{len(res['traites'])} déstocké(s)")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[MySifa] clôture à la fin prévue : tour en échec ({e})")
        await asyncio.sleep(900)


async def _boucle_coherence():
    """Toutes les 30 minutes, fait tourner les contrôleurs de cohérence
    (app/services/coherence.py). Aucun appel à l'IA : des règles en code."""
    from app.core.database import get_db as _get_db
    from app.services import coherence as _coherence

    await asyncio.sleep(300)
    while True:
        try:
            res = await asyncio.to_thread(_coherence.tour, _get_db)
            print(f"[MySifa] cohérence : {res.get('ouverts', 0)} écart(s) ouvert(s), "
                  f"{res.get('nouveaux', 0)} nouveau(x), {res.get('resolus', 0)} résolu(s)"
                  + (f", contrôleurs en échec : {', '.join(res['erreurs'])}" if res.get("erreurs") else ""))
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[MySifa] cohérence : tour en échec ({e})")
        await asyncio.sleep(1800)


async def _boucle_parapheur():
    """Toutes les 15 minutes, expire les demandes de signature échues et
    relance les signataires qui tardent (MyTools › Parapheur ; jours ouvrés,
    8 h – 18 h, rythme réglé par demande). Prod uniquement, comme les autres
    boucles qui écrivent ou envoient : v1 a déjà quitté le lifespan."""
    from app.core.database import get_db as _get_db
    from app.services import parapheur as _parapheur

    await asyncio.sleep(180)
    while True:
        try:
            res = await asyncio.to_thread(_parapheur.tour, _get_db)
            if res.get("relances") or res.get("expirees"):
                print(f"[MySifa] parapheur : {res['relances']} relance(s), {res['expirees']} demande(s) expirée(s)")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[MySifa] parapheur : tour en échec ({e})")
        await asyncio.sleep(900)


async def _boucle_taches_stock():
    """Toutes les 15 minutes, lance les tâches périodiques des produits finis
    qui sont dues : remise en forme des désignations (chaque semaine) et
    rapport des valorisations suspectes (toutes les deux semaines, depuis la
    boîte logistique). Rythme et destinataires dans config.py (PF_VALO_ALERTE_*,
    PF_LIBELLES_*). Prod uniquement."""
    from app.core.database import get_db as _get_db
    from app.services import stock_taches as _taches

    await asyncio.sleep(240)
    while True:
        try:
            res = await asyncio.to_thread(_taches.tour, _get_db)
            for cle, val in res.items():
                print(f"[MySifa] tâche stock {cle} : {val}")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[MySifa] tâches stock : tour en échec ({e})")
        await asyncio.sleep(900)


async def _boucle_emails_commandes():
    """Toutes les 5 minutes, relève et trie la boîte des commandes si l'agent
    est activé dans MyExpé › Emails commandes."""
    from app.core.database import get_db as _get_db
    from app.services import emails_commandes as _emails

    await asyncio.sleep(120)
    while True:
        try:
            res = await asyncio.to_thread(_emails.tour_automatique, _get_db)
            if res and (res["nouveaux"] or res["classes"]):
                print(f"[MySifa] emails commandes : {res['nouveaux']} relevé(s), {res['classes']} classé(s)")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[MySifa] emails commandes : tour en échec ({e})")
        await asyncio.sleep(300)

app = FastAPI(title=APP_TITLE, version=APP_VERSION, lifespan=lifespan)



@app.exception_handler(Exception)
async def _journaliser_erreur(request: Request, exc: Exception):
    """Toute exception non rattrapee laisse une trace, quoi qu'il arrive.

    Avant ce gestionnaire, une erreur inattendue produisait un 500 anonyme :
    l'operateur voyait un ecran casse, et il ne restait rien pour comprendre.
    Desormais elle est ecrite dans le journal avec sa trace, sa route et son
    utilisateur — et envoyee a Sentry si un DSN est configure.

    La reponse rendue reste volontairement muette : un message d'erreur
    technique renseigne autant l'attaquant que l'utilisateur.

    Note d'implementation : ce gestionnaire est appele par ServerErrorMiddleware,
    qui attend une REPONSE. Re-lever ici ne redonnerait pas le comportement par
    defaut — ca remonterait jusqu'au serveur ASGI et couperait la connexion sans
    rien renvoyer au navigateur.
    """
    from app.core.monitoring import journaliser_exception

    journaliser_exception(request, exc)
    return JSONResponse(status_code=500, content={"detail": "Erreur interne."})


# Static assets (chat widget, etc.)
app.mount("/static", StaticFiles(directory="static"), name="static")

_uploads_root = UPLOADS_ROOT
os.makedirs(os.path.join(_uploads_root, "traca"), exist_ok=True)
os.makedirs(os.path.join(_uploads_root, "avatars"), exist_ok=True)
os.makedirs(os.path.join(_uploads_root, "chat"), exist_ok=True)
app.mount("/uploads", StaticFiles(directory=_uploads_root), name="uploads")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def no_cache_planning(request: Request, call_next):
    """Évite cache navigateur / proxy sur les données vivantes.

    MyStock a rejoint la liste : ses quantités, ses besoins et ses rattachements
    de documents changent à chaque geste d'un opérateur. Sans en-tête explicite,
    le navigateur applique son cache heuristique et sert une réponse périmée —
    concrètement, un OF rattaché n'apparaissait qu'après un rechargement forcé.
    """
    response = await call_next(request)
    p = request.url.path
    if (p.startswith("/api/planning") or p == "/planning" or p.startswith("/portail/ao/")
            or p.startswith("/api/maintenance/")
            or p.startswith("/api/stock/") or p.startswith("/api/of/")
            or p.startswith("/api/fiches-techniques/")):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
    elif p.startswith("/static/"):
        # Assets statiques. Deux regimes, parce que tous n'ont pas le meme risque.
        #
        # Le code (JS/CSS) : `no-cache` — le navigateur garde le fichier mais
        # REVALIDE avant de le servir. StaticFiles renvoie un ETag ; tant que le
        # fichier n'a pas bouge, la reponse est un 304 de quelques octets. Le
        # cout est un aller-retour conditionnel, le gain est qu'un utilisateur ne
        # peut plus tourner 24h sur un JS perime apres une promotion.
        #
        # C'etait le regime precedent qui posait probleme : 24h de cache ferme,
        # invalides a la main par un `?v=N` qu'il fallait penser a incrementer.
        # Sur 485 balises, 110 seulement portaient ce marqueur — et rien ne
        # signalait les 375 autres. Le bug qui en resulte est le pire genre :
        # il n'existe que chez une personne, et disparait quand elle vide son
        # cache.
        #
        # Les medias (images, polices, sons) gardent le cache ferme : leur
        # contenu ne change pratiquement jamais, et ils pesent lourd.
        if p.endswith((".js", ".css", ".json", ".map")):
            response.headers["Cache-Control"] = "no-cache"
        else:
            response.headers["Cache-Control"] = "public, max-age=86400"
    return response


@app.middleware("http")
async def router_hote_erp(request: Request, call_next):
    """Sert le nouvel ERP sur son sous-domaine (erp.mysifa.com).

    Sur un Host de `ERP2_HOSTS`, toute page est servie sous `ERP2_PREFIXE` :
    `erp.mysifa.com/ventes` devient `/_erp/ventes`. L'API, les fichiers
    statiques et les uploads restent communs — même application, même session.
    Sur tout autre Host, `ERP2_PREFIXE` n'existe pas : l'ERP ne se consulte
    que par son adresse.
    """
    hote = (request.headers.get("host") or "").split(":")[0].strip().lower()
    p = request.scope.get("path") or "/"
    dans_prefixe = p == ERP2_PREFIXE or p.startswith(ERP2_PREFIXE + "/")
    if hote in ERP2_HOSTS:
        if not dans_prefixe and not p.startswith(("/api/", "/static/", "/uploads/")) and p not in CHEMINS_PUBLICS[1:]:
            nouveau = ERP2_PREFIXE + p
            request.scope["path"] = nouveau
            request.scope["raw_path"] = nouveau.encode("utf-8")
    elif dans_prefixe:
        return Response(status_code=404)
    return await call_next(request)


_slow_logger = logging.getLogger("mysifa.slow")


@app.middleware("http")
async def log_slow_requests(request: Request, call_next):
    """Trace les requetes lentes (> SLOW_REQUEST_MS) dans le journal systemd.

    Mesure le temps applicatif (routing + handler + DB). Ne logge ni cookie,
    ni token, ni body — uniquement methode, chemin, statut et duree.
    Consultation : journalctl -u mysifa | grep "requete lente"
    """
    if not SLOW_REQUEST_MS:
        return await call_next(request)
    t0 = time.perf_counter()
    response = await call_next(request)
    dur_ms = (time.perf_counter() - t0) * 1000
    if dur_ms >= SLOW_REQUEST_MS:
        _slow_logger.warning(
            "requete lente : %s %s -> %s en %.0f ms",
            request.method, request.url.path, response.status_code, dur_ms,
        )
    return response


# ── Bandeau staging v1 ───────────────────────────────────────────────────────
# Injecté dans toutes les réponses HTML lorsque ENV_NAME=v1, pour qu'il apparaisse
# sur les pages standalone (profil, calendrier, db_viewer, settings, planning,
# fabrication, etc.) en plus du shell principal (app/web/html.py).
# Pas d'effet en prod (v2) : la fonction sort tôt si IS_STAGING est faux.
_STAGING_BANDEAU_CSS = (
    "<style>"
    ".staging-bandeau{position:fixed;top:0;left:0;right:0;height:24px;background:#dc2626;"
    "color:#fff;font-size:11px;font-weight:700;letter-spacing:.5px;text-transform:uppercase;"
    "display:flex;align-items:center;justify-content:center;gap:10px;z-index:99999;"
    "font-family:'Segoe UI',system-ui,sans-serif;box-shadow:0 1px 6px rgba(220,38,38,.4);"
    "pointer-events:none}"
    ".staging-bandeau::before{content:\"●\";color:#fef2f2;font-size:9px;line-height:1}"
    "body{padding-top:24px!important}"
    "body .sidebar{top:24px!important}"
    # Une sidebar en 100vh décalée de 24 px perdait ses 24 derniers pixels
    # (version, déconnexion) sous le bas de l'écran. Sous 900 px elle est un
    # tiroir fixe, borné en haut et en bas : rien à corriger.
    "@media (min-width:901px){body .sidebar{height:calc(100vh - 24px)!important;"
    "min-height:calc(100vh - 24px)!important;max-height:calc(100vh - 24px)!important}}"
    "body .mobile-topbar{top:24px!important}"
    "@media (max-width:600px){.staging-bandeau{white-space:nowrap;overflow:hidden;justify-content:flex-start;padding:0 8px}}"
    "</style>"
)
_STAGING_BANDEAU_HTML = (
    '<div class="staging-bandeau">'
    'v1 — Bac à sable · ce qui est saisi ici sera effacé cette nuit'
    '</div>'
)
_BODY_OPEN_RE = re.compile(rb"(<body[^>]*>)", re.IGNORECASE)

# ── Réécritures favicons sur v1 ──────────────────────────────────────────────
# Les pages standalone (stock_page, expe_page, planning_rh_page, etc.) ont leur
# propre <link rel="icon"> hardcodé sur un favicon spécifique au module (SVG
# cyan sur fond foncé). Sur v1, on veut le MyS light partout — impossible de
# confondre l'onglet avec la prod. On remplace donc les paths dans le HTML
# servi. Le patch côté JS (mysifa_favicon_badge.js) arrive trop tard pour
# éviter que Chrome cache le premier favicon dark.
_STAGING_FAVICON_REWRITES: list[tuple[bytes, bytes]] = [
    # Icônes MySifa génériques
    (b"/static/mys_icon_1024.png", b"/static/mys_icon-light_1024.png"),
    (b"/static/mys_icon_512.png",  b"/static/mys_icon-light_512.png"),
    (b"/static/mys_icon_192.png",  b"/static/mys_icon-light_192.png"),
    (b"/static/mys_icon_180.png",  b"/static/mys_icon-light_180.png"),
    (b"/static/favicon-32.png",    b"/static/favicon-light-32.png"),
    (b"/static/favicon-16.png",    b"/static/favicon-light-16.png"),
    (b"/static/favicon.ico",       b"/static/favicon-light-32.png"),
    # Favicons spécifiques modules → MyS light équivalent (Chrome se débrouille
    # avec la taille, on garde le PNG le plus proche).
    (b"/static/stock_favicon.svg",           b"/static/mys_icon-light_192.png"),
    (b"/static/stock_favicon-32.png",        b"/static/favicon-light-32.png"),
    (b"/static/stock_favicon-180.png",       b"/static/mys_icon-light_180.png"),
    (b"/static/stock_favicon-192.png",       b"/static/mys_icon-light_192.png"),
    (b"/static/stock_favicon-512.png",       b"/static/mys_icon-light_512.png"),
    (b"/static/expe_favicon.svg",            b"/static/mys_icon-light_192.png"),
    (b"/static/expe_favicon-32.png",         b"/static/favicon-light-32.png"),
    (b"/static/expe_favicon-180.png",        b"/static/mys_icon-light_180.png"),
    (b"/static/expe_favicon-192.png",        b"/static/mys_icon-light_192.png"),
    (b"/static/expe_favicon-512.png",        b"/static/mys_icon-light_512.png"),
    (b"/static/expe_portail_favicon.svg",    b"/static/mys_icon-light_192.png"),
    (b"/static/expe_portail_favicon-32.png", b"/static/favicon-light-32.png"),
    (b"/static/expe_portail_favicon-180.png",b"/static/mys_icon-light_180.png"),
    (b"/static/planning_rh_favicon.svg",     b"/static/mys_icon-light_192.png"),
    (b"/static/planning_rh_favicon-32.png",  b"/static/favicon-light-32.png"),
    (b"/static/planning_rh_favicon-180.png", b"/static/mys_icon-light_180.png"),
    (b"/static/planning_rh_favicon-192.png", b"/static/mys_icon-light_192.png"),
    (b"/static/planning_rh_favicon-512.png", b"/static/mys_icon-light_512.png"),
]


_INJECT_FAV_LINK = (
    b'<link rel="icon" type="image/png" sizes="192x192" '
    b'href="/static/mys_icon-light_192.png">'
)


def _apply_staging_html_rewrites(body_bytes: bytes) -> bytes:
    """Applique les réécritures spécifiques v1 : favicons dark → light + titre."""
    for old, new in _STAGING_FAVICON_REWRITES:
        if old in body_bytes:
            body_bytes = body_bytes.replace(old, new)
    # Si la page ne déclare AUCUN <link rel="icon">, on en injecte un pointant
    # sur le MyS light. Nécessaire pour compta_page, expe_page, etc. qui n'ont
    # pas de favicon en dur et retomberaient sur /favicon.ico (déjà géré côté
    # route, mais Chrome le cache différemment).
    if b'rel="icon"' not in body_bytes and b"rel='icon'" not in body_bytes:
        if b"</head>" in body_bytes:
            body_bytes = body_bytes.replace(
                b"</head>", _INJECT_FAV_LINK + b"</head>", 1
            )
    # Titre onglet : ajoute " test" avant </title> pour marquer visuellement v1.
    # Ne re-remplace pas si "MySifa test</title>" est déjà présent (portail html.py).
    body_bytes = re.sub(
        rb"MySifa</title>",
        b"MySifa test</title>",
        body_bytes,
    )
    return body_bytes


@app.middleware("http")
async def inject_staging_bandeau(request: Request, call_next):
    """Injecte le bandeau staging + réécrit les favicons dark → light quand ENV_NAME=v1."""
    response = await call_next(request)
    if not IS_STAGING:
        return response
    content_type = response.headers.get("content-type", "")
    if "text/html" not in content_type.lower():
        return response
    if not hasattr(response, "body_iterator"):
        return response
    body_bytes = b""
    async for chunk in response.body_iterator:
        body_bytes += chunk if isinstance(chunk, (bytes, bytearray)) else chunk.encode("utf-8")
    # Portail (html.py) : identifié par l'id="msf-staging-bandeau" du <div bandeau>.
    # Il gère déjà bandeau + favicon light + titre "MySifa test" via ses propres
    # placeholders — on ne touche à rien pour éviter de doubler les injections.
    # Note : ne pas se baser sur la simple présence du mot "staging-bandeau",
    # qui apparaît aussi comme classe CSS body ("has-staging-bandeau") dans
    # prod_page.py et d'autres pages standalone qui doivent, elles, être réécrites.
    is_portal = b'id="msf-staging-bandeau"' in body_bytes
    if is_portal:
        new_headers = {k: v for k, v in response.headers.items() if k.lower() != "content-length"}
        return Response(
            content=body_bytes,
            status_code=response.status_code,
            headers=new_headers,
            media_type=response.media_type,
        )
    # Pages standalone : réécritures favicons + titre.
    body_bytes = _apply_staging_html_rewrites(body_bytes)
    # Injection CSS avant </head>
    css_bytes = _STAGING_BANDEAU_CSS.encode("utf-8")
    if b"</head>" in body_bytes:
        body_bytes = body_bytes.replace(b"</head>", css_bytes + b"</head>", 1)
    # Injection HTML juste après <body…>
    bandeau_bytes = _STAGING_BANDEAU_HTML.encode("utf-8")
    new_body, count = _BODY_OPEN_RE.subn(rb"\1" + bandeau_bytes, body_bytes, count=1)
    if count == 0:
        # Pas de balise <body> : on n'a pas affaire à un document HTML complet, on laisse tel quel
        new_body = body_bytes
    new_headers = {k: v for k, v in response.headers.items() if k.lower() != "content-length"}
    return Response(
        content=new_body,
        status_code=response.status_code,
        headers=new_headers,
        media_type=response.media_type,
    )


# ── Création rapide de tâche (Option+T) ─────────────────────────────────────
# Le script est injecté dans TOUTES les réponses HTML plutôt qu'ajouté page par
# page : MySifa compte une vingtaine de pages standalone, et un raccourci global
# qui manque sur l'une d'elles serait un bug invisible jusqu'au jour où on
# l'utilise là. Un seul point d'insertion, aucune page oubliée.
#
# Coût pour les autres rôles : un <script> de 20 Ko en cache navigateur, aucun
# appel réseau tant que le raccourci n'a pas servi (le script résout le rôle
# paresseusement). html2canvas n'est chargé qu'à la première capture.
_TACHE_QUICK_TAG = b'<script src="/static/mysifa_tache_quick.js?v=6" defer></script>'
# Même logique pour la capture de blocs en widget d'accueil (mysifa_blocs.js) :
# un bloc capturable doit l'être sur toutes les pages, sans liste à tenir.
_BLOCS_TAG = f'<script src="/static/mysifa_blocs.js?v={APP_VERSION}" defer></script>'.encode()
# Téléphone : aucune page ne déborde en largeur. Toutes les pages, y compris celles
# qui n'ont pas les boutons flottants (MyRH).
_LARGEUR_TAG = b'<script src="/static/mysifa_largeur_mobile.js?v=7"></script>'
# Une fenêtre ouverte ne fait plus défiler la page derrière elle (26/11/2026) :
# toutes les pages, toutes leurs fenêtres, sans rien à ajouter page par page.
_FOND_TAG = b'<script src="/static/mysifa_fond_fige.js?v=2" defer></script>'
_BODY_CLOSE_RE = re.compile(rb"</body>", re.IGNORECASE)
_HEAD_OPEN_RE = re.compile(rb"<head(?:\s[^>]*)?>", re.IGNORECASE)

# ── Boutons flottants (messagerie, post-it, assistant IA, calculette…) ──────
# Même principe : injectés dans toute page connectée qui ne les inclut pas
# déjà, au lieu d'être recopiés page par page — plusieurs modules n'en avaient
# aucun. Le réglage par appli (Paramètres › Audit › Widgets et tableaux de
# bord, app/services/boutons_flottants.py) part dans le <head> : réglage lu
# par les scripts, et CSS qui masque les boutons coupés. Un script absent de la
# page n'est ajouté que si son bouton est actif dans cette appli.
_BOUTONS_CSS = (
    (b"/static/mysifa_dock.css", None),
    (b"/static/mysifa_postit.css", "postit"),
    (b"/static/mysifa_ai_chat.css", "ia"),
)
# Ordre de chargement imposé : le dock d'abord, la messagerie dans l'ordre de
# ses trois fichiers, le démarreur en dernier.
_BOUTONS_JS = (
    (b"/static/mysifa_dock.js", None),
    # Efface la barre sous une fenêtre ouverte, sur téléphone. Jamais inclus
    # par une page : c'est ici qu'il arrive partout.
    (b"/static/mysifa_dock_fenetres.js", None),
    # Sur téléphone, range tous les boutons dans une feuille (poignée ou onglet).
    (b"/static/mysifa_outils_mobile.js", None),
    (b"/static/mysifa_postit.js", "postit"),
    (b"/static/mysifa_calc.js", "calculette"),
    (b"/static/mysifa_ai_chat.js", "ia"),
    (b"/static/chat_mentions.js", "messagerie"),
    (b"/static/chat_widget.js", "messagerie"),
    (b"/static/chat_widget_v2.js", "messagerie"),
    # Historique, recherche, fils, sourdine, temps réel (points d'accroche de _CW).
    (b"/static/chat_widget_plus.js", "messagerie"),
    # Conversation ouverte dans l'adresse (?chat=) : aucune page ne l'inclut.
    (b"/static/chat_url.js", "messagerie"),
    # « Écouter une réunion » : ouvre /reunions/ecoute.
    (b"/static/mysifa_ecoute_fab.js", "ecoute"),
)


# /static/ est servi avec 24 h de cache : un fichier modifié doit changer
# d'adresse. À incrémenter avec les inclusions explicites des pages.
_VERSION_ASSET = {
    b"/static/mysifa_ai_chat.css": b"?v=4",
    b"/static/mysifa_ai_chat.js": b"?v=4",
    b"/static/chat_url.js": b"?v=1",
    b"/static/chat_widget.js": b"?v=24",
    b"/static/chat_widget_v2.js": b"?v=12",
    b"/static/chat_widget_plus.js": b"?v=1",
    b"/static/chat_mentions.js": b"?v=2",
    b"/static/mysifa_ecoute_fab.js": b"?v=1",
    b"/static/mysifa_dock.js": b"?v=5",
    b"/static/mysifa_dock_fenetres.js": b"?v=2",
    b"/static/mysifa_outils_mobile.js": b"?v=4",
    b"/static/mysifa_postit.css": b"?v=12",
    b"/static/mysifa_postit.js": b"?v=16",
}


def _boutons_flottants(request: Request, body: bytes) -> tuple[bytes, bytes]:
    """(ce qui va dans le <head>, ce qui va avant </body>) pour cette page."""
    from app.services import boutons_flottants as _bf
    appli = _bf.appli_de_chemin(request.url.path)
    if not appli:
        return b"", b""
    from app.core.database import get_db as _gdb
    reglages = _bf.reglages_en_cache(_gdb)
    tete = _bf.tete_de_page(reglages, appli).encode("utf-8")
    # Sans session, la page renvoie vers la connexion : rien à démarrer. Dans
    # un widget d'accueil ou une iframe (?widget=, ?embed=), pas de boutons.
    q = request.query_params
    if not request.cookies.get("sifa_token") or "widget" in q or q.get("embed") == "1":
        return tete, b""
    off = set(_bf.coupes(reglages, appli))
    if "ecoute" not in off:
        # L'écoute appartient à l'espace Réunions (ROLES_REUNIONS) : pas de
        # bouton pour les autres rôles.
        try:
            from config import ROLES_REUNIONS as _rr
            from services.auth_service import effective_role as _er, get_current_user as _gcu
            if _er(_gcu(request)) not in _rr:
                off.add("ecoute")
        except Exception:
            off.add("ecoute")
    pied = b""
    for chemin, cle in _BOUTONS_CSS:
        if chemin not in body and (cle is None or cle not in off):
            pied += b'<link rel="stylesheet" href="' + chemin + _VERSION_ASSET.get(chemin, b"") + b'">'
    for chemin, cle in _BOUTONS_JS:
        if chemin + b'"' not in body and chemin + b"?" not in body and (cle is None or cle not in off):
            pied += b'<script src="' + chemin + _VERSION_ASSET.get(chemin, b"") + b'"></script>'
    pied += ('<script src="/static/mysifa_boutons.js?v=%s"></script>' % APP_VERSION).encode()
    return tete, pied


@app.middleware("http")
async def inject_tache_quick(request: Request, call_next):
    response = await call_next(request)
    if "text/html" not in response.headers.get("content-type", "").lower():
        return response
    # Deux formes de réponse à gérer : le flux normal (body_iterator) et la
    # Response déjà matérialisée que renvoie inject_staging_bandeau sur v1.
    # Ne traiter que le flux ferait sauter l'injection sur TOUT le staging —
    # c'est-à-dire précisément là où on teste.
    if hasattr(response, "body_iterator"):
        body = b""
        async for chunk in response.body_iterator:
            body += chunk if isinstance(chunk, (bytes, bytearray)) else chunk.encode("utf-8")
    else:
        body = getattr(response, "body", b"") or b""
        if not body:
            return response
    # Les portails fournisseur/expédition sont publics : pas de session MySifa,
    # donc rien à y injecter.
    p = request.url.path
    _tags = b"".join(t for t in (_TACHE_QUICK_TAG, _BLOCS_TAG) if t not in body)
    _tete = b""
    # Le site vitrine (/website) est une maquette du site public : aucun outil
    # interne (boutons flottants, raccourci tâche, capture de blocs) n'y apparaît.
    _vitrine = p.startswith("/website")
    # Le nouvel ERP a sa propre coque : aucun outil de MySifa n'y est injecté.
    # Test sur le Host, pas sur le chemin : ce middleware voit l'URL d'origine.
    if (request.headers.get("host") or "").split(":")[0].strip().lower() in ERP2_HOSTS:
        _vitrine = True
    if not p.startswith("/portail/") and not _vitrine and b"mysifa-boutons-off" not in body and b"__MYSIFA_BOUTONS__=" not in body:
        try:
            _tete, _pied = _boutons_flottants(request, body)
            _tags = _pied + _tags
        except Exception:
            # Un réglage illisible ne doit jamais casser une page.
            _tete = b""
    # Dans le <head> : la page est contenue dès sa construction, sans image trop large.
    if not p.startswith("/portail/") and not _vitrine and _LARGEUR_TAG not in body:
        _tete = _LARGEUR_TAG + _tete
    if not p.startswith("/portail/") and not _vitrine and _FOND_TAG not in body:
        _tete = _FOND_TAG + _tete
    # Écran de chargement sur téléphone : le premier élément du document, pour remplacer
    # la page blanche. Une réponse sans <head> n'est pas une page qu'on ouvre.
    if not p.startswith(("/portail/", "/api/", "/static/")) and not _vitrine and not KERNSE_THEME and _HEAD_OPEN_RE.search(body):
        from app.services import ecran_chargement as _ec
        _tete = _ec.tete_de_page() + (_ec.images_demarrage() if p == "/" else b"") + _tete
    if _tete:
        _h = _HEAD_OPEN_RE.search(body)
        if _h:
            body = body[:_h.end()] + _tete + body[_h.end():]
        else:
            _tags = _tete + _tags
    if p.startswith("/portail/") or _vitrine or not _tags:
        new_body = body
    else:
        # Insertion avant le DERNIER </body>, jamais le premier. Plusieurs pages
        # (MyStock onglet Traçabilité, Saisie prod) embarquent un document HTML
        # complet dans une chaîne JS pour la fenêtre d'impression : un "</body>"
        # apparaît donc au milieu du code, bien avant la vraie fermeture du
        # document. Injecter la balise à cet endroit plaçait un "</script>" brut
        # à l'intérieur d'un <script> — le parser HTML y ferme le script, le JS
        # est tronqué ("Unexpected end of input") et tout le reste du code
        # s'affiche en texte brut dans la page.
        _closes = list(_BODY_CLOSE_RE.finditer(body))
        if _closes:
            _pos = _closes[-1].start()
            new_body = body[:_pos] + _tags + body[_pos:]
        else:
            new_body = body
    headers = {k: v for k, v in response.headers.items() if k.lower() != "content-length"}
    return Response(
        content=new_body,
        status_code=response.status_code,
        headers=headers,
        media_type=response.media_type,
    )


# ── Journal des actions ─────────────────────────────────────────────────────
# Filet de journalisation : toute ecriture aboutie entre dans audit_logs, meme
# dans les modules ou aucun appel explicite a log_action n'a ete pose. Ajoute
# AVANT GZip pour rester a l'interieur de la compression, et cede le pas aux
# appels explicites des routers, plus precis (voir app/core/audit_middleware.py).
app.add_middleware(AuditMiddleware)

# Requête en cours (API appelée + page d'origine) lisible par les services :
# le suivi de l'usage IA s'en sert pour dire d'où vient chaque appel
# (app/core/requete_courante.py).
app.add_middleware(RequeteCouranteMiddleware)

# Référencement : X-Robots-Tag « noindex » partout sauf l'accueil public de la prod
# (app/core/noindex.py).
app.add_middleware(NoindexMiddleware)

# Compression des reponses (>1 Ko). Ajoute en dernier => middleware le plus
# externe : compresse apres l'injection du bandeau staging (qui lit le HTML
# en clair). Pages HTML inline 250-780 Ko => ~5-8x plus legeres sur le reseau.
app.add_middleware(GZipMiddleware, minimum_size=1000)

app.include_router(auth_router)
app.include_router(router_imports)
app.include_router(router_filters)
app.include_router(router_historique)
app.include_router(router_production)
app.include_router(router_stats)
app.include_router(router_dossiers)
app.include_router(router_saisies)
app.include_router(router_rentabilite)
app.include_router(router_matiere_prix, prefix="/api/matiere")
app.include_router(planning_router)
app.include_router(router_stock)
app.include_router(besoins_matieres_router)
app.include_router(planning_stock_matiere_router)
app.include_router(planning_typologies_router)
app.include_router(reconciliation_router)
app.include_router(support_router)
app.include_router(arret_seuils_router)
app.include_router(encres_router)
app.include_router(messages_router)
app.include_router(compta_router)
app.include_router(planning_page_router)
app.include_router(prod_page_router)
app.include_router(stock_page_router)
app.include_router(salle_encre_page_router)
app.include_router(compta_page_router)
app.include_router(myrh_page_router)
app.include_router(expe_page_router)
app.include_router(devis_page_router)
app.include_router(expe_departs_router, prefix="/api/expe")
app.include_router(expe_pilotage_router, prefix="/api/expe")
app.include_router(expe_emails_router, prefix="/api/expe")
app.include_router(expe_carburant_router, prefix="/api/expe")
app.include_router(expe_tarifs_router, prefix="/api/expe")
app.include_router(coherence_router)
app.include_router(settings_accueil_router)
app.include_router(prod_ecarts_router)
app.include_router(settings_api_router)
app.include_router(clients_api_router)
app.include_router(settings_page_router)
app.include_router(fabrication_api_router)
app.include_router(fab_relais_router)
app.include_router(traca_api_router)
app.include_router(fsc_negoce_router)
app.include_router(of_import_router, prefix="")
# Étape « Planning » de la fenêtre OF : relier ou créer le dossier (22/11/2026).
app.include_router(of_doublons_router)
app.include_router(of_planning_router)
# Memoire produit : fiche par reference (series passees, scans d'OF termines,
# savoirs d'atelier). L'import ne suffit pas — sans include_router les routes
# /api/produits/* repondent 404 sans aucune trace serveur.
app.include_router(produits_memoire_router)
app.include_router(fabrication_page_router)
app.include_router(planning_rh_api_router)
app.include_router(planning_rh_demandes_router)
app.include_router(planning_rh_outils_router)
app.include_router(planning_rh_fermetures_router)
app.include_router(planning_rh_heures_router)
app.include_router(planning_rh_page_router)
app.include_router(paie_api_router)
app.include_router(rh_outil_api_router)
app.include_router(rh_outil_contrat_api_router)
app.include_router(rh_outil_comptes_api_router)
app.include_router(rh_outil_formations_api_router)
app.include_router(rh_outil_pieces_api_router)
app.include_router(rh_outil_postes_api_router)
app.include_router(paie_page_router)
app.include_router(widget_router)
app.include_router(db_viewer_api_router)
app.include_router(db_viewer_page_router)
app.include_router(diagnostic_api_router)
app.include_router(profil_page_router)
app.include_router(website_page_router)
app.include_router(messages_page_router)
app.include_router(calendrier_api_router)
app.include_router(calendrier_page_router)
app.include_router(ai_router)
app.include_router(translate_router)
app.include_router(chat_router)
app.include_router(alerts_router)
app.include_router(perf_router)
app.include_router(portail_router)
# Avant postit_router : /api/postits/modeles serait lu comme /api/postits/{postit_id}.
app.include_router(notes_outils_router)
app.include_router(notes_fichiers_router)
app.include_router(postit_router)
app.include_router(accueil_widgets_router)
# Avant ao_router : /api/ao/prospects ne doit pas tomber sur une route /api/ao/{id}.
app.include_router(ao_prospects_router)
app.include_router(ao_router)
app.include_router(ao_portail_html_router)
app.include_router(ao_portail_api_router)
app.include_router(expe_portail_html_router)
app.include_router(expe_portail_api_router)
app.include_router(ao_page_router)
app.include_router(pricing_router)
app.include_router(pricing_fiches_router)
app.include_router(pricing_page_router)
app.include_router(bridge_router)
app.include_router(machine_signaux_router)
app.include_router(machine_direct_router)
app.include_router(bat_api_router)
app.include_router(bat_page_router)
app.include_router(qualite_api_router)
app.include_router(qualite_ged_router)
app.include_router(qualite_ged_lot_router)
app.include_router(qualite_fsc_router)
app.include_router(qualite_eudr_router)
app.include_router(qualite_formulaires_router)
app.include_router(maintenance_alertes_ia_router)
app.include_router(aide_machine_router)
app.include_router(maintenance_alertes_stats_router)
app.include_router(controle_produit_router)
app.include_router(poids_colle_router)
app.include_router(portail_espace_api_router)
app.include_router(portail_espace_html_router)
app.include_router(eudr_portail_html_router)
app.include_router(eudr_portail_api_router)
app.include_router(qualite_page_router)
app.include_router(tools_page_router)
app.include_router(tools_convertir_router)
app.include_router(tools_cartons_router)
app.include_router(tools_parapheur_router)
app.include_router(tools_parapheur_espace_router)
app.include_router(tools_pdf_ia_router)
app.include_router(tools_pdf_router)
app.include_router(tools_image_router)
app.include_router(pwa_router)
app.include_router(push_router)
app.include_router(notifications_router)
app.include_router(maintenance_page_router)
app.include_router(maintenance_events_router)
app.include_router(rapports_prod_api_router)
# Avant reunions_api_router : /api/reunions/ecoutes serait lu comme /api/reunions/{id}.
app.include_router(reunions_ecoute_router)
app.include_router(reunions_api_router)
app.include_router(reunions_page_router)
app.include_router(notes_page_router)
app.include_router(coffre_api_router)
app.include_router(rh_coffre_api_router)
app.include_router(coffre_page_router)
app.include_router(rh_coffre_page_router)
app.include_router(learning_api_router)
app.include_router(guides_api_router)
app.include_router(learning_page_router)
app.include_router(print_router)
app.include_router(print_specifiques_router)
app.include_router(etiq_impression_router)
app.include_router(etiq_atelier_router)
app.include_router(etiq_avance_router)
app.include_router(taches_api_router)
app.include_router(taches_page_router)
# Les deux : sans include_router, /api/erp/* renverrait un 404 silencieux.
app.include_router(erp_api_router)
app.include_router(erp_page_router)
app.include_router(adv_api_router)
app.include_router(adv_page_router)
app.include_router(erp2_api_router)
app.include_router(erp2_page_router)
app.include_router(rvgi_api_router)
app.include_router(stock_compare_router)
app.include_router(stock_ecarts_rvgi_router)
app.include_router(stock_taches_router)
app.include_router(salle_encre_router)
app.include_router(mp_variantes_router)
app.include_router(bobines_montees_router)
app.include_router(changement_laize_router)
app.include_router(outils_router)
app.include_router(rvgi_tiers_router)
# Serveur MCP (POST /mcp) : lecture seule, authentifie par cle API a portee
# mcp:read. Sans include_router, le connecteur Claude tombe sur un 404.
app.include_router(mcp_router)
# GET /mcp : la page. POST /mcp : le protocole. Deux routeurs, un chemin.
app.include_router(mcp_page_router)
# OAuth du serveur MCP : metadonnees .well-known, enregistrement dynamique,
# consentement et jetons. Sans lui, le 401 de /mcp envoie le connecteur Claude
# vers des metadonnees inexistantes — c'est tout le sens de ce routeur.
app.include_router(mcp_oauth_router)


@app.get("/healthz", include_in_schema=False)
def healthz():
    """Sonde de santé — utilisée par le script de promotion v1→v2 pour valider
    qu'une mise à jour n'a pas cassé l'instance. Pong DB minimal sans toucher
    aux tables métier ; échec → réponse non-200 → rollback automatique."""
    from fastapi.responses import JSONResponse
    try:
        from app.core.database import get_db
        with get_db() as _conn:
            _conn.execute("SELECT 1").fetchone()
        return JSONResponse({
            "status": "ok",
            "env": ENV_NAME,
            "version": APP_VERSION,
        })
    except Exception as e:
        return JSONResponse(
            {"status": "ko", "env": ENV_NAME, "version": APP_VERSION, "error": str(e)[:200]},
            status_code=503,
        )


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    # Sur v1 (staging), on sert directement le PNG light — les pages qui n'ont
    # pas de <link rel="icon"> en dur (compta_page, expe_page…) tombent sur
    # /favicon.ico par défaut et doivent aussi voir le MyS clair.
    if IS_STAGING:
        return FileResponse(os.path.join(BASE_DIR, "static", "favicon-light-32.png"))
    return FileResponse(os.path.join(BASE_DIR, "static", "favicon.ico"))


@app.get("/", response_class=HTMLResponse)
def serve_frontend(request: Request):
    # Sans cookie de session : visiteur ou moteur, qui reçoit le titre et les balises de l'accueil public.
    return render_frontend_html("portal", visiteur=not request.cookies.get(COOKIE_NAME))

@app.get("/users")
def users_redirect():
    return RedirectResponse(url="/settings", status_code=302)

if __name__ == "__main__":
    import uvicorn
    # timeout_graceful_shutdown : sans lui, l'arrêt attend que TOUTES les
    # connexions se ferment, flux SSE du chat compris (/api/chat/stream), qui
    # ne se ferment jamais. systemd tuait le processus au bout de 90 s : 90 s
    # de 502 à chaque promotion depuis le 07/12/2026. Au-delà de 5 s, les
    # connexions encore ouvertes sont coupées ; les navigateurs se reconnectent.
    uvicorn.run("main:app", host=HOST, port=PORT, reload=False, timeout_graceful_shutdown=5)
