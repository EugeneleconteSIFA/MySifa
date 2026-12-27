"""
SIFA — Configuration & constantes v0.6
"""
import os
import re
from pathlib import Path

# Charge .env à la racine du projet (local + VPS) avant lecture des variables.
_env_file = Path(__file__).resolve().parent / ".env"
if _env_file.is_file():
    try:
        from dotenv import load_dotenv
        load_dotenv(_env_file)
    except ImportError:
        pass
import json
import secrets

# ─── Chemins ──────────────────────────────────────────────────────
BASE_DIR   = os.path.dirname(os.path.abspath(__file__))
BAT_LOGO_PATH = os.path.join(BASE_DIR, "static", "sifa_logo.png")
DATA_DIR   = os.path.join(BASE_DIR, "data")
# Une seule base applicative : défaut data/production.db. Surcharge : variable d'environnement DB_PATH.
# Sauvegarde : copier ce fichier + data/uploads/ ; optionnel : operations.json, data/emplacements_plan.csv
DB_PATH    = os.getenv("DB_PATH", os.path.join(DATA_DIR, "production.db"))
UPLOAD_DIR = os.path.join(DATA_DIR, "uploads")
# Racine des assets uploadés et servis via /uploads/* (chat, avatars, traca).
# Distincte de UPLOAD_DIR (qui reste sur data/uploads/ pour les imports métier).
# Surcharge via UPLOADS_ROOT : permet à v1 (staging) de partager le même dossier
# que v2 (prod), comme c'est déjà le cas pour la DB. Évite les 404 sur les pièces
# jointes du chat quand un message est envoyé depuis l'autre instance.
UPLOADS_ROOT = os.getenv("UPLOADS_ROOT", os.path.join(BASE_DIR, "uploads"))
# Dossier de SECOURS en lecture seule pour les fichiers métier déposés (scans
# d'OF, PDF d'OF, pièces des savoirs) : v1 reçoit la base de prod chaque nuit
# mais pas ses fichiers. Pointé sur le data/uploads de prod, il laisse v1 lire
# ce qu'il n'a pas. Vide = désactivé (défaut, et toujours en prod).
# Voir app/services/fichiers_secours.py.
UPLOAD_SECOURS_DIR = os.getenv("UPLOAD_SECOURS_DIR", "")

# Miroir en lecture seule de l'ERP RVGI (base HFSQL `sifa_cs`), alimenté par
# scripts/import_rvgi_csv.py. Fichier séparé de DB_PATH à dessein : il est
# entièrement reconstructible depuis l'ERP, n'a donc rien à faire dans les
# backups de production ni dans les migrations. Absent = l'app ERP se signale
# vide au lieu de planter.
ERP_MIRROR_DB = os.getenv("ERP_MIRROR_DB", os.path.join(DATA_DIR, "erp_mirror.db"))

# Données machine lues sur les automates (OPC UA), poussées par un collecteur
# du réseau SIFA. Étude : docs/donnees-machine-opcua.md. Deux fichiers séparés
# de DB_PATH à dessein : la promotion sauvegarde et RESTAURE production.db, et
# une restauration effacerait les heures de signaux reçues entre-temps — qui,
# elles, ne sont reconstructibles nulle part (l'automate ne garde rien).
#   MACHINE_SIGNAUX_BRUTS_DB : chaque changement de valeur, rétention glissante ;
#   MACHINE_SIGNAUX_DB       : dernière valeur, collecteurs, agrégats, événements.
MACHINE_SIGNAUX_DB = os.getenv("MACHINE_SIGNAUX_DB", os.path.join(DATA_DIR, "machine_signaux.db"))
MACHINE_SIGNAUX_BRUTS_DB = os.getenv(
    "MACHINE_SIGNAUX_BRUTS_DB", os.path.join(DATA_DIR, "machine_signaux_bruts.db")
)
MACHINE_BRUTS_RETENTION_JOURS = int(os.getenv("MACHINE_BRUTS_RETENTION_JOURS", "90"))

# Mise à jour du miroir à la demande (bouton « Mettre à jour » de l'ERP et de
# l'ADV) : le poste SIFA relève les demandes toutes les N minutes, comptées
# depuis minuit (tâche planifiée « MySifa - Synchro RVGI a la demande » de
# scripts/sync_rvgi.ps1). La durée d'une synchro sert d'estimation tant que
# l'historique des demandes n'en donne pas une meilleure (médiane des
# dernières). À aligner sur le poste si sa tâche change.
RVGI_RELEVE_MINUTES = int(os.getenv("RVGI_RELEVE_MINUTES", "2"))
RVGI_SYNCHRO_DUREE_S = int(os.getenv("RVGI_SYNCHRO_DUREE_S", "120"))

os.makedirs(DATA_DIR,   exist_ok=True)
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(UPLOADS_ROOT, exist_ok=True)

# ─── App ──────────────────────────────────────────────────────────
APP_VERSION = "3.6.5"

# ─── Branding paramétrable — règle #1 CLAUDE.md (SIFA = défaut) ────
# Ces variables permettent à une instance client Kernse de rebrander toute
# l'app sans modifier une seule ligne de code. Elles sont lues par
# `app/web/login_assets.py`, `html.py`, tous les rendus HTML de la sidebar,
# du portail et des footers. Défaut : « MySifa » / « SIFA » (comportement
# historique inchangé pour la prod SIFA).

# Nom affiché en wordmark, titres, footers.
APP_NAME = os.getenv("APP_NAME", "MySifa")

# Fuseau de l'atelier : « aujourd'hui » des calculs serveur (statuts de
# maintenance…), le même que celui du navigateur des utilisateurs.
FUSEAU_HORAIRE = os.getenv("FUSEAU_HORAIRE", "Europe/Paris")

# Relevés des indicateurs d'accueil (app/services/accueil_releves.py) : heure
# à laquelle la valeur du jour est figée, au format HH:MM, heure de Paris. Le
# premier passage à partir de cette heure écrit la valeur ; les suivants ne
# mettent plus à jour que le minimum et le maximum. 18 h = fin de journée de
# travail (décision du 13/10/2026).
RELEVES_HEURE_FIGEE = os.getenv("RELEVES_HEURE_FIGEE", "18:00")

# Seuil (ms) au-dela duquel une requete HTTP est loggee comme lente
# (middleware log_slow_requests dans main.py). 0 = desactive.
SLOW_REQUEST_MS = int(os.getenv("SLOW_REQUEST_MS", "500"))

# Indice de coupure du wordmark pour l'affichage bicolore. Ex. :
#   "MySifa" + APP_SPLIT=2 → "My" (couleur principale) + "Sifa" (accent)
#   "Kernse" + APP_SPLIT=1 → "K"  + "ernse"
_APP_SPLIT_RAW = int(os.getenv("APP_SPLIT", "2"))
APP_SPLIT       = max(1, min(_APP_SPLIT_RAW, max(1, len(APP_NAME) - 1)))
APP_NAME_PREFIX = APP_NAME[:APP_SPLIT]
APP_NAME_SUFFIX = APP_NAME[APP_SPLIT:]

# Nom de l'organisation propriétaire de l'instance (utilisé dans le footer,
# les emails, la meta description).
APP_ORG_NAME = os.getenv("APP_ORG_NAME", "SIFA")
# Logo des documents PDF de Mes notes (page de garde, en-tête). Vide = sans logo.
NOTES_PDF_LOGO = os.getenv("NOTES_PDF_LOGO", BAT_LOGO_PATH)
# Adresse postale de l'organisation (en-tête des documents créés dans l'Éditeur
# PDF), une ligne par « \n » dans le .env. Vide : l'en-tête ne montre que le nom et le logo.
APP_ORG_ADRESSE = os.getenv("APP_ORG_ADRESSE", "").replace("\\n", "\n")

# Sous-titre du login et du portail.
APP_TAGLINE = os.getenv(
    "APP_TAGLINE",
    "Portail interne — Production, stocks et outils métier",
)

# Petit texte sous « Connexion » (« Accès réservé au personnel SIFA »).
APP_LOGIN_HINT = os.getenv(
    "APP_LOGIN_HINT",
    f"Accès réservé au personnel {APP_ORG_NAME}",
)

# Grand titre affiché sur la login DA Kernse (KERNSE_THEME=1 uniquement).
# Ex. « Bienvenue. » suivi de « Portail interne Kernse. » — split en 2 lignes
# pour la mise en page grande typo Poppins de la maquette.
APP_WELCOME_TITLE = os.getenv("APP_WELCOME_TITLE", "Bienvenue.")
APP_WELCOME_SUB = os.getenv(
    "APP_WELCOME_SUB",
    f"Portail interne {APP_NAME}.",
)

# Tagline riche multi-ligne pour la login DA Kernse (au-dessus de la card).
# APP_TAGLINE reste utilisée pour le sous-titre court MySifa historique.
APP_TAGLINE_RICH = os.getenv(
    "APP_TAGLINE_RICH",
    "Production, stocks, planning, comptabilité, appels d'offre — "
    "tous les outils métier au même endroit, avec la palette de "
    "commandes ⌘K pour aller vite.",
)

# Texte affiché à côté du point vert dans le footer login DA Kernse.
APP_STATUS_TEXT = os.getenv("APP_STATUS_TEXT", "Service opérationnel")

# Titre API / OpenAPI. Par défaut = APP_NAME.
APP_TITLE = os.getenv("APP_TITLE", APP_NAME)

# Onglet navigateur & SEO.
# Titre et description de la page d'accueil publique (« / ») : ce que Google affiche.
# Le titre commence par le nom de l'appli, 70 caractères au plus ; la description fait
# 140 à 160 caractères. Seul « / » est indexable (voir SEO_INDEXABLE).
APP_PAGE_TITLE = os.getenv(
    "APP_PAGE_TITLE",
    f"{APP_NAME} · Gestion de production de {APP_ORG_NAME}, fabricant d'étiquettes",
)
APP_META_DESCRIPTION = os.getenv(
    "APP_META_DESCRIPTION",
    f"{APP_NAME}, le portail de gestion de production de {APP_ORG_NAME}, fabricant d'étiquettes : "
    "saisies opérateurs, planning machine, stocks, qualité et expéditions dans un seul outil.",
)
# Image d'aperçu des partages (Open Graph, 1200×630) et auteur cité dans les données structurées.
APP_OG_IMAGE = os.getenv("APP_OG_IMAGE", "/static/og-mysifa.png")
APP_AUTHOR_NAME = os.getenv("APP_AUTHOR_NAME", "Eugène Leconte")
APP_AUTHOR_URL = os.getenv("APP_AUTHOR_URL", "https://www.kernse.fr/")

# Thème visuel : dark cyan MySifa (défaut) ou clair navy/orange Kernse.
# Active via KERNSE_THEME=1 dans le .env de l'instance client.
KERNSE_THEME = os.getenv("KERNSE_THEME", "0") in {"1", "true", "True", "yes", "YES"}

# Couleur barre d'état mobile (dérivée du thème actif).
THEME_COLOR_META = os.getenv(
    "THEME_COLOR_META",
    "#f6f4ef" if KERNSE_THEME else "#0a0e17",
)

# Page planning (/planning) — titre d'onglet.
APP_PLANNING_PAGE_TITLE = os.getenv(
    "APP_PLANNING_PAGE_TITLE",
    f"Planning — {APP_NAME}",
)

HOST        = "0.0.0.0"
PORT        = int(os.getenv("PORT", 8000))

# ─── Environnement (v1 staging / v2 prod) ────────────────────────────
# ENV_NAME : "v2" (prod, défaut) ou "v1" (staging). Les deux instances tournent
# côte à côte sur le VPS (v2:8000, v1:8002).
#
# v1 a sa PROPRE base : un script (mysifa-v1-resync-db.sh, hors dépôt) la
# remplace chaque nuit par une copie de celle de v2. Écrire sur v1 ne touche
# donc jamais la production — en revanche tout ce qui y est saisi disparaît à
# la resync suivante. C'est ce que doit dire le bandeau, et rien d'autre.
#
# Toute valeur autre que "v1" est traitée comme prod (sécurité par défaut).
ENV_NAME = os.getenv("ENV_NAME", "v2").strip().lower()

# Dépôt GitHub lu par Paramètres › Déploiement pour afficher l'état de la CI
# de staging avant de promouvoir. GITHUB_TOKEN (lecture seule, facultatif)
# évite la limite de 60 appels/heure de l'API anonyme.
GITHUB_REPO = os.getenv("GITHUB_REPO", "EugeneleconteSIFA/MySifa").strip()
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "").strip()

# SENTRY_DSN : remontee des erreurs de production. Vide = desactive, et le code
# ne tente meme pas l'import de sentry_sdk. Voir app/core/monitoring.py.
SENTRY_DSN = os.getenv("SENTRY_DSN", "").strip()
IS_STAGING = (ENV_NAME == "v1")
# Référencement : seule la page d'accueil de l'instance de prod, sur son domaine public
# (public_base_url()), est ouverte aux moteurs. Staging, ERP et toutes les autres pages
# (modules, portail Espace, API) répondent « noindex » (app/core/noindex.py).
SEO_INDEXABLE = os.getenv("SEO_INDEXABLE", "0" if IS_STAGING else "1").strip().lower() in {"1", "true", "yes"}

# MIGRATIONS_DISABLED : désactive les migrations de schéma au boot.
#
# Actif par défaut sur v1. Conséquence à connaître : une migration livrée sur
# v1 ne s'y applique PAS. Le schéma de v1 est celui que la resync nocturne lui
# apporte, donc celui de la prod. Tester sur v1 une fonctionnalité qui ajoute
# des colonnes suppose donc soit de lancer v1 avec MIGRATIONS_DISABLED=0, soit
# d'attendre que la prod ait migré puis resynchronisé.
_migrations_default = "1" if IS_STAGING else "0"
MIGRATIONS_DISABLED = os.getenv("MIGRATIONS_DISABLED", _migrations_default) in {"1", "true", "True", "yes", "YES"}

# ─── Feature flags ────────────────────────────────────────────────
# PROD_STANDALONE : sert /prod depuis app/web/prod_page.py (page standalone) plutôt
# que depuis le monolithe html.py via render_frontend_html("prod"). La migration
# Phase 2 a sorti tout le code MyProd vers static/mysifa_prod_core.{js,css}.
# Activé par défaut depuis la phase 2m (juin 2026). Pour repasser temporairement
# au rendu via le monolithe (rollback debug), mettre PROD_STANDALONE=0 dans .env.
# Sera retiré complètement en phase 2n (suppression du code Prod du monolithe).
PROD_STANDALONE = os.getenv("PROD_STANDALONE", "1") in {"1", "true", "True", "yes", "YES"}

# Rôles qui arrivent sur le Planning de production quand ils ouvrent MyProd
# (adresse /prod nue : un lien qui vise un onglet précis y mène toujours).
PROD_ARRIVEE_PLANNING_ROLES = ("superadmin", "direction", "administration")

# MAINTENANCE_OPEN_BETA : ouvre l'accès du module Maintenance aux opérateurs
# (rôle `fabrication`) pendant la phase de test. Quand désactivé (0, défaut),
# seuls les rôles admin (superadmin, direction, administration) peuvent y
# entrer. Passer à 1 dans le .env pour laisser les opérateurs tester leur
# vue « Mes tâches » sur v1 avant la promotion en prod. Les endpoints API
# vérifient ce flag côté serveur — inutile de patcher la sidebar seule.
MAINTENANCE_OPEN_BETA = os.getenv("MAINTENANCE_OPEN_BETA", "0") in {"1", "true", "True", "yes", "YES"}

# Type de contrôle ouvert d'office par l'Analyse de l'historique des alertes
# (Maintenance › Alertes). Nom tel qu'affiché dans le filtre « Type de
# contrôle » ; absent de la liste, l'Analyse prend le type le plus validé.
MAINTENANCE_ANALYSE_TYPE_DEFAUT = os.getenv("MAINTENANCE_ANALYSE_TYPE_DEFAUT", "Inspection des produits finis")

# ─── Support (email) ───────────────────────────────────────────────
# Objectif: permettre au front d'envoyer un message au support via un endpoint FastAPI.
# Configuration SMTP via variables d'environnement (prod).
SUPPORT_TO_EMAIL = os.getenv("SUPPORT_TO_EMAIL", "eleconte@sifa.pro")
SUPPORT_EMAIL_PROVIDER = os.getenv("SUPPORT_EMAIL_PROVIDER", "graph")  # graph | smtp
SUPPORT_EMAIL_DISABLED = os.getenv("SUPPORT_EMAIL_DISABLED", "0") in {"1", "true", "True", "yes", "YES"}

# ─── Support (Microsoft Graph) ─────────────────────────────────────
# Envoi sans SMTP (recommandé quand SMTP AUTH est désactivé sur le tenant).
MS_TENANT_ID = os.getenv("MS_TENANT_ID", "")
MS_CLIENT_ID = os.getenv("MS_CLIENT_ID", "")
MS_CLIENT_SECRET = os.getenv("MS_CLIENT_SECRET", "")
MS_SENDER_UPN = os.getenv("MS_SENDER_UPN", "")  # ex: eleconte@sifa.pro (mailbox autorisée à envoyer)

SMTP_HOST      = os.getenv("SMTP_HOST", "")
SMTP_PORT      = int(os.getenv("SMTP_PORT", 587))
SMTP_USER      = os.getenv("SMTP_USER", "")
SMTP_PASS      = os.getenv("SMTP_PASS", "")
SMTP_FROM      = os.getenv("SMTP_FROM", "noreply@mysifa.fr")
SMTP_FROM_NAME = os.getenv("SMTP_FROM_NAME", "MySifa")
SMTP_TLS       = os.getenv("SMTP_TLS", "1") not in {"0", "false", "False", "no", "NO"}
SUPPORT_EMAIL_DEBUG = os.getenv("SUPPORT_EMAIL_DEBUG", "0") in {"1", "true", "True", "yes", "YES"}

# ─── MyExpé — devis transporteurs (envoi et suivi d'engagement) ────
# Boîte partagée qui EXPÉDIE les demandes de tarif. Le transporteur doit
# reconnaître le service expéditions, pas la personne qui a cliqué : le
# créateur de la demande passe en copie, jamais en expéditeur. Laisser vide
# retombe sur MS_SENDER_UPN (comportement historique).
EXPE_DEVIS_FROM = os.getenv("EXPE_DEVIS_FROM", "expeditions@sifa.pro")
# Copie systématique EN PLUS du créateur. Vide par défaut : depuis que la
# boîte expéditions est l'expéditrice, elle garde déjà sa copie dans
# « Éléments envoyés » — l'y remettre en copie ferait un doublon.
EXPE_DEVIS_CC = os.getenv("EXPE_DEVIS_CC", "")
# Pays de destination proposé à la création d'une demande de devis transport.
EXPE_DEVIS_PAYS_DEFAUT = os.getenv("EXPE_DEVIS_PAYS_DEFAUT", "France")
# Pays de destination reconnus par le comparateur de tarifs et les demandes de
# devis : code ISO -> libellés acceptés, le premier est celui affiché. Une
# grille étrangère code ses zones avec ce préfixe (« BE10 » = codes postaux
# belges en 10xx). Ajouter un pays ici suffit à le proposer au comparateur.
EXPE_PAYS_DESTINATION = {
    "FR": ("France",),
    "BE": ("Belgique", "Belgium", "België", "Belgie"),
    "NL": ("Pays-Bas", "Netherlands", "Nederland", "Hollande"),
    "LU": ("Luxembourg",),
    "DE": ("Allemagne", "Germany", "Deutschland"),
    "ES": ("Espagne", "Spain", "España"),
    "IT": ("Italie", "Italy", "Italia"),
    "PT": ("Portugal",),
    "CH": ("Suisse", "Switzerland", "Schweiz"),
    "AT": ("Autriche", "Austria", "Österreich"),
    "GB": ("Royaume-Uni", "United Kingdom", "UK", "Angleterre"),
    "IE": ("Irlande", "Ireland"),
    "DK": ("Danemark", "Denmark", "Danmark"),
    "PL": ("Pologne", "Poland", "Polska"),
}
# Adresses publiques depuis lesquelles une ouverture d'email ne peut être que
# la nôtre (nos bureaux, le VPS). Liste séparée par des virgules : IP exacte
# (« 92.154.13.4 ») ou préfixe terminé par un point (« 92.154.13. »).
# Ce filtre ne couvre PAS les ouvertures via Outlook Web ou mobile, qui
# partent des serveurs Microsoft : le reclassement manuel est là pour ça.
EXPE_IPS_INTERNES = os.getenv("EXPE_IPS_INTERNES", "")

# ─── Sécurité ─────────────────────────────────────────────────────
SECRET_KEY    = os.getenv("SECRET_KEY", secrets.token_hex(32))
SESSION_HOURS = 6
COOKIE_NAME   = "sifa_token"

# ─── Rôles ────────────────────────────────────────────────────────
# direction              : accès total (même droits qu'administration pour l'instant)
# administration_ventes  : gestion complète côté ADV (ex-rôle "administration", split juillet 2026)
# administration_technique : mêmes droits que administration_ventes pour l'instant, entité distincte
# fabrication            : lecture seule sur ses propres données
ROLE_DIRECTION                = "direction"
# Rôle historique conservé comme alias pour la compatibilité (imports, code externe).
# En base, tous les users basculent en `administration_ventes` via la migration v163.
# Le super admin déplace ensuite manuellement ceux qui doivent être `administration_technique`.
ROLE_ADMINISTRATION           = "administration"
ROLE_ADMINISTRATION_VENTES    = "administration_ventes"
ROLE_ADMINISTRATION_TECHNIQUE = "administration_technique"
ROLE_FABRICATION              = "fabrication"
ROLE_LOGISTIQUE               = "logistique"
ROLE_COMPTABILITE             = "comptabilite"
ROLE_EXPEDITION               = "expedition"
ROLE_COMMERCIAL               = "commercial"
ROLE_SUPERADMIN               = "superadmin"

# Sous-ensemble « famille administration » : les deux rôles issus du split partagent
# strictement les mêmes droits sur MySifa (juillet 2026). Utiliser ce set partout où
# le rôle `administration` était référencé auparavant, plutôt que de dupliquer.
ROLES_ADMINISTRATION_ALL = {
    ROLE_ADMINISTRATION,            # legacy, si un user n'a pas encore été migré
    ROLE_ADMINISTRATION_VENTES,
    ROLE_ADMINISTRATION_TECHNIQUE,
}

# Compte technique : seul cet email peut porter le rôle superadmin (contrôlé côté API).
SUPERADMIN_EMAIL = "eleconte@sifa.pro"

# Rôles ayant accès aux fonctions d'administration (imports, dossiers, stats, etc.)
ROLES_ADMIN = {ROLE_DIRECTION, ROLE_SUPERADMIN} | ROLES_ADMINISTRATION_ALL

# Sessions sans déconnexion : ces rôles ne sont pas renvoyés à l'écran de
# connexion au bout de SESSION_HOURS. Leur session dure SESSION_HOURS_PERMANENTE
# et se prolonge d'autant à chaque visite (au plus une écriture par jour).
# 400 jours = plafond de durée de vie d'un cookie imposé par Chrome.
ROLES_SESSION_PERMANENTE = set(ROLES_ADMIN)
SESSION_HOURS_PERMANENTE = int(os.getenv("SESSION_HOURS_PERMANENTE", str(400 * 24)))


def session_hours_for_role(role: str) -> int:
    """Durée de session (heures) attribuée à un rôle réel."""
    if role in ROLES_SESSION_PERMANENTE:
        return SESSION_HOURS_PERMANENTE
    return SESSION_HOURS

# Rôles autorisés à ouvrir un accès MCP à un agent externe (écran de
# consentement OAuth). Un jeton accordé ici donne la lecture de la production et
# du miroir RVGI : c'est une décision de direction, pas une manipulation
# d'atelier. Surchargeable par MCP_OAUTH_ROLES dans `.env` (liste séparée par
# des virgules).
MCP_OAUTH_ROLES = frozenset(
    r.strip() for r in os.getenv("MCP_OAUTH_ROLES", f"{ROLE_SUPERADMIN},{ROLE_DIRECTION}").split(",")
    if r.strip()
)

# MyExpé — onglet Pilotage (tableau de bord amont des expéditions).
# Restreint volontairement pendant le rodage : l'écran croise le planning et le
# carnet RVGI, et tant que les dossiers de planning soldés ne sont pas nettoyés,
# ses compteurs demandent une lecture avertie. À élargir à `expedition` et
# `logistique` quand les chiffres seront stabilisés.
ROLES_EXPE_PILOTAGE = {ROLE_DIRECTION, ROLE_SUPERADMIN}
# Emails de commandes : même rodage que le pilotage.
ROLES_EXPE_EMAILS = ROLES_EXPE_PILOTAGE
ROLES_STOCK = {ROLE_DIRECTION, ROLE_LOGISTIQUE, ROLE_EXPEDITION, ROLE_COMMERCIAL, ROLE_FABRICATION, ROLE_SUPERADMIN} | ROLES_ADMINISTRATION_ALL

# MyStock — zone « Au sol - à expédier » : stock prêt à expédier (code technique, affiché « Au sol - à expédier »)
STOCK_EMPLACEMENT_AU_SOL = "Z0"
STOCK_EMPLACEMENT_AU_SOL_LABEL = "Au sol - à expédier"
STOCK_EMPLACEMENT_SORTIE_PROD = "Z1"
STOCK_EMPLACEMENT_SORTIE_PROD_LABEL = "En attente - sortie de prod"

# MyStock — unité de vente par défaut d'une référence produit fini auto-créée
# à l'entrée Z1 (aucune fiche produit préexistante). SIFA vend à l'étiquette ;
# une instance Kernse surcharge via STOCK_UNITE_VENTE_DEFAUT dans son .env.
STOCK_UNITE_VENTE_DEFAUT = os.getenv("STOCK_UNITE_VENTE_DEFAUT", "étiquette")

# MyStock — unité dans laquelle se compte une matière tenue à l'unité
# (`matieres_premieres.stock_a_l_unite`), par catégorie. La première est le
# défaut. Singulier : l'affichage met au pluriel.
STOCK_UNITES_COMPTAGE = {
    "mandrin": ("tube", "mandrin", "bague"),
    "carton": ("carton",),
}


def unites_comptage(categorie):
    """Unités de comptage proposées pour une catégorie, ou ()."""
    return STOCK_UNITES_COMPTAGE.get((categorie or "").strip().lower(), ())


# Consommables dont le prix unitaire se saisit directement dans MyStock (fiche
# matière et valorisation), par l'administration. Les matières de production
# (frontal, glassine, complexe, adhésif, encre) gardent leur prix dans Coûts
# matières, où vivent devise, transport et taxes.
STOCK_CATEGORIES_PRIX_DIRECT = ("carton", "mandrin", "palette", "autre")


def categorie_prix_direct(categorie):
    """Le prix unitaire de cette catégorie se saisit-il dans MyStock ?"""
    return (categorie or "").strip().lower() in STOCK_CATEGORIES_PRIX_DIRECT


# Transport d'un produit fini importé, ajouté à son prix de valorisation sur
# demande (bouton de la ligne) : transport = prix HT / diviseur. 9 → 1/9e.
PF_TRANSPORT_IMPORT_DIVISEUR = float(os.getenv("PF_TRANSPORT_IMPORT_DIVISEUR", "9"))

# Unités de contenant tenues pour identiques quand on reprend un prix RVGI sur
# un produit fini (un produit « carton » vendu à la « boite »).
PF_UNITES_EQUIVALENTES = (("carton", "boite", "box"),)

# Plafond de vitesse machine (m/min), unique pour tout MySifa. Au-delà, le
# métrage saisi est une faute de compteur (chiffre en trop, 03 et 89 à la même
# minute) : le déstockage refuse de s'en servir, les écrans affichent « erreur
# saisie », la saisie atelier demande confirmation, et la série est écartée des
# repères de cadence. Ramené de 400 à 200 le 15/10/2026 : les machines
# tournent autour de 75-100 m/min.
PROD_VITESSE_MAX_M_MIN = float(os.getenv("PROD_VITESSE_MAX_M_MIN", "200"))

# « Passer la main » (saisie de production) : durée pendant laquelle le relais
# impose sa machine au conducteur qui reprend, avant le Planning RH. Couvre un
# poste de nuit qui passe minuit.
FAB_RELAIS_VALIDITE_HEURES = int(os.getenv("FAB_RELAIS_VALIDITE_HEURES", "12"))
# Délai pour mener le relais à son terme une fois le code du conducteur vérifié.
FAB_RELAIS_DELAI_SECONDES = int(os.getenv("FAB_RELAIS_DELAI_SECONDES", "300"))
# Qui peut reprendre une machine : tenu le poste « conducteur » au Planning RH
# sur ce nombre de semaines (les aides-conducteurs ont le même rôle de compte).
FAB_RELAIS_SEMAINES_RH = int(os.getenv("FAB_RELAIS_SEMAINES_RH", "8"))

# Délai de réaction au passage calage → production (minutes). La machine
# démarre, puis le conducteur clique « Production » et relève le compteur :
# le clic arrive en retard. Sur un dossier court, ce retard pèse lourd
# (9932856 - L1 du 20/11/2026 : 687 m en 4,8 min = 143 m/min affichés pour
# une machine qui tourne autour de 100). Ce délai est retiré du calage et
# rendu à la production à chaque calage directement suivi d'une production,
# sans jamais dépasser la durée du calage. 0 désactive la correction.
PROD_DELAI_REACTION_CALAGE_MIN = float(os.getenv("PROD_DELAI_REACTION_CALAGE_MIN", "3"))

# Part de la vitesse conducteur que represente la vitesse du devis. Le devis
# chiffre une vitesse moyenne, inferieure a celle que le conducteur regle :
# la vitesse theorique comparee au reel est donc devis / part. Le chiffre
# stocke dans `devis.vitesse_theorique` reste celui du classeur.
DEVIS_VITESSE_PART_CONDUCTEUR = float(os.getenv("DEVIS_VITESSE_PART_CONDUCTEUR", "0.8"))

# ─── Certification FSC ────────────────────────────────────────────
# Volontairement mono-certification : FSC est le seul référentiel dont SIFA a
# besoin aujourd'hui, et généraliser en « certifications » (PEFC, ISCC…) ferait
# porter le coût d'une abstraction à un besoin qui n'existe pas encore. Ce qui
# est fait ici, en revanche, c'est de sortir TOUS les libellés et le texte
# atelier du code : une instance Kernse qui devrait basculer sur un autre
# référentiel n'aura à toucher qu'à ce bloc et aux `.env`, pas aux templates.
#
# Les 5 claims sont ceux de la matière reçue (stock_receptions.fsc_type_claim).
# Le produit fini, lui, ne porte qu'un booléen (lots_stock.fsc) : décision
# produit assumée, la finesse du claim reste en amont, côté bobine.
FSC_CLAIM_LABELS = {
    "non_fsc":        "Non FSC",
    "fsc_100":        "FSC 100%",
    "fsc_mix":        "FSC Mix",
    "fsc_mix_credit": "FSC Mix Credit",
    "fsc_recycled":   "FSC Recycled",
}
# Claims sélectionnables comme EXIGENCE sur un dossier de fabrication : on ne
# peut pas « exiger du non certifié », donc non_fsc est exclu de cette liste.
FSC_CLAIMS_REQUERABLES = ("fsc_100", "fsc_mix", "fsc_mix_credit", "fsc_recycled")
# Défaut quand on coche « Certification FSC requise » : FSC Mix est le claim
# très majoritaire chez SIFA. Sans ce défaut explicite, le <select> retombait
# sur sa première option (FSC 100%) et un dossier Mix partait mal étiqueté.
FSC_CLAIM_DEFAUT = os.getenv("FSC_CLAIM_DEFAUT", "fsc_mix")

# Rôles autorisés à DÉCLARER l'allégation FSC d'une réception quand le registre
# des approvisionnements ne la porte pas (livraison antérieure à la chaîne de
# contrôle, ligne RVGI absente). La déclaration exige un justificatif écrit
# (BL, facture) et reste marquée `fsc_source = declaration_manuelle` : elle se
# distingue toujours d'une allégation constatée sur le registre.
FSC_DECLARATION_MANUELLE_ROLES = frozenset(
    r.strip() for r in os.getenv(
        "FSC_DECLARATION_MANUELLE_ROLES", "superadmin,direction,administration"
    ).split(",") if r.strip()
)

# Consigne atelier affichée en permanence sur la saisie de production dès que
# le dossier courant est FSC. Volontairement figée dans le code (pas de CRUD
# Paramètres) : c'est une exigence de chaîne de contrôle, pas une préférence
# d'affichage — on ne veut pas qu'elle puisse être vidée depuis l'interface.
FSC_WARNING_PROD = os.getenv(
    "FSC_WARNING_PROD",
    "Dossier FSC — utiliser exclusivement de la matière certifiée FSC "
    "(étiquettes vertes impératives) · "
    "traçabilité matière impérative (scanner chaque bobine) · "
    "entrée du produit fini en stock Z1 obligatoire",
)

# ─── FSC — portée des certificats fournisseurs (MyQualité › Certifications SIFA)
# Ce qu'un fournisseur a le DROIT de livrer, tel qu'écrit dans la portée de son
# certificat ou sur la base publique FSC. Distinct de FSC_CLAIM_LABELS, qui
# décrit le claim d'une réception précise : un certificat peut couvrir
# « FSC Recycled Credit » ou « FSC Controlled Wood » sans que SIFA n'en ait
# jamais reçu, et ajouter ces codes au <select> de réception l'aurait encombré
# pour rien. `famille` rapproche les deux vocabulaires (un certificat « FSC Mix
# Credit » couvre une réception saisie « FSC Mix Credit » ; « FSC Recycled
# Credit » couvre « FSC Recycled »).
FSC_CLAIMS_PORTEE = {
    "fsc_100":             {"label": "FSC 100%",             "famille": "fsc_100"},
    "fsc_mix":             {"label": "FSC Mix",              "famille": "fsc_mix"},
    "fsc_mix_credit":      {"label": "FSC Mix Credit",       "famille": "fsc_mix_credit"},
    "fsc_recycled":        {"label": "FSC Recycled",         "famille": "fsc_recycled"},
    "fsc_recycled_credit": {"label": "FSC Recycled Credit",  "famille": "fsc_recycled"},
    "fsc_controlled_wood": {"label": "FSC Controlled Wood",  "famille": "fsc_controlled_wood"},
}
# ─── FSC — classification produit (FSC-STD-40-004a, branche « P ») ────
# Ce que le certificat d'un fournisseur COUVRE, par opposition à
# FSC_CLAIMS_PORTEE juste au-dessus, qui dit sous quelle ALLÉGATION il a le
# droit de livrer. Les deux questions sont indépendantes : un certificat peut
# couvrir P7.8 Étiquettes adhésives sans autoriser autre chose que du
# Controlled Wood, qui ne donne droit à aucune allégation sur le produit fini.
# C'est la portée qui répond à « ce certificat couvre-t-il ce que nous
# achetons ? », et c'est elle que l'auditeur CoC regarde en premier.
#
# Référentiel de la norme, pas de SIFA : il ne s'édite pas dans Paramètres, il
# ne bouge que quand FSC publie une version du standard. Le libellé anglais est
# celui qui figure sur les dossiers de certification, donc celui que la lecture
# automatique retrouve dans le texte du PDF.
#
# La hiérarchie des codes EST la règle de couverture : « P2 » couvre P2.4.13,
# « P7.6 » ne couvre pas « P7.8 ». Voir app/services/fsc_classification.py.
# Source : FSC-STD-40-004a V3-0, FSC Product Classification.
FSC_PORTEES_PRODUIT: dict[str, dict[str, str]] = {
    "P1":       {"fr": "Pâte",                              "en": "Pulp"},
    "P1.1":     {"fr": "Pâte mécanique blanchie",           "en": "Mechanical pulp, bleached"},
    "P1.1.1":   {"fr": "Pâte de meule",                     "en": "Groundwood"},
    "P1.1.2":   {"fr": "Pâte de raffineur",                 "en": "Refiner pulp"},
    "P1.2":     {"fr": "Pâte mécanique écrue",              "en": "Mechanical pulp, unbleached"},
    "P1.2.1":   {"fr": "Pâte de meule",                     "en": "Groundwood"},
    "P1.2.2":   {"fr": "Pâte de raffineur",                 "en": "Refiner pulp"},
    "P1.3":     {"fr": "Pâte chimique",                     "en": "Chemical pulp"},
    "P1.3.1":   {"fr": "Pâte chimique blanchie",            "en": "Chemical pulp, bleached"},
    "P1.3.2":   {"fr": "Pâte chimique écrue",               "en": "Chemical pulp, unbleached"},
    "P1.4":     {"fr": "Pâte mi-chimique",                  "en": "Semi-chemical pulp"},
    "P1.4.1":   {"fr": "Pâte mi-chimique blanchie",         "en": "Semi-chemical pulp, bleached"},
    "P1.4.2":   {"fr": "Pâte mi-chimique écrue",            "en": "Semi-chemical pulp, unbleached"},
    "P1.5":     {"fr": "Pâte à dissoudre",                  "en": "Dissolving pulp"},
    "P1.5.1":   {"fr": "Cellulose de spécialité",           "en": "Specialty cellulose"},
    "P1.5.2":   {"fr": "Film de cellulose régénérée",       "en": "Regenerated cellulose film"},
    "P1.6":     {"fr": "Pâte de papier récupéré",           "en": "Pulp from recovered paper"},
    "P1.6.1":   {"fr": "Pâte recyclée désencrée",           "en": "Recovered pulp, deinked"},
    "P1.6.2":   {"fr": "Pâte recyclée non désencrée",       "en": "Recovered pulp, not deinked"},
    "P1.7":     {"fr": "Dérivés cellulosiques",             "en": "Cellulose derivatives"},
    "P1.7.1":   {"fr": "Éther de cellulose",                "en": "Cellulose ether"},
    "P1.7.2":   {"fr": "Éther mixte de cellulose",          "en": "Cellulose mixed ether"},
    "P1.7.3":   {"fr": "Ester de cellulose",                "en": "Cellulose ester"},
    "P1.8":     {"fr": "Nanocellulose",                     "en": "Nanocellulose"},
    "P1.8.1":   {"fr": "Nanofibrille de cellulose",         "en": "Cellulose nanofibril (CNF)"},
    "P1.8.2":   {"fr": "Nanocristal de cellulose",          "en": "Cellulose nanocrystal (CNC)"},
    "P1.8.3":   {"fr": "Cellulose bactérienne",             "en": "Bacterial cellulose (BC)"},
    "P1.8.4":   {"fr": "Nanofibre de cellulose électrofilée", "en": "Electrospun cellulose nanofiber (ECNF)"},

    "P2":       {"fr": "Papier",                            "en": "Paper"},
    "P2.1":     {"fr": "Papier d'impression et de communication", "en": "Copying, printing, communication paper"},
    "P2.1.1":   {"fr": "Papier couché",                     "en": "Coated paper"},
    "P2.1.2":   {"fr": "Papier non couché",                 "en": "Uncoated paper"},
    "P2.2":     {"fr": "Papier journal",                    "en": "Newsprint"},
    "P2.3":     {"fr": "Papier d'emballage et de conditionnement", "en": "Wrapping and packaging paper"},
    "P2.4":     {"fr": "Papier de spécialité",              "en": "Specialty paper"},
    "P2.4.1":   {"fr": "Papiers imprégnés",                 "en": "Impregnated papers"},
    "P2.4.2":   {"fr": "Papiers support photographique",    "en": "Photographic base papers"},
    "P2.4.3":   {"fr": "Papiers thermographiques",          "en": "Thermographic papers"},
    "P2.4.4":   {"fr": "Papiers translucides",              "en": "Translucent papers"},
    "P2.4.5":   {"fr": "Papiers autocopiants et carbone",   "en": "Self-copying and carbon papers"},
    "P2.4.6":   {"fr": "Papiers à cigarette",               "en": "Cigarette papers"},
    "P2.4.7":   {"fr": "Papiers filtre",                    "en": "Filter papers"},
    "P2.4.8":   {"fr": "Papiers crêpés",                    "en": "Crepe papers"},
    "P2.4.9":   {"fr": "Papiers gaufrés et perforés",       "en": "Embossed paper and perforated paper"},
    "P2.4.10":  {"fr": "Papiers composites",                "en": "Composite papers"},
    "P2.4.11":  {"fr": "Support de papier peint",           "en": "Wallpaper base"},
    "P2.4.12":  {"fr": "Papier de sécurité",                "en": "Security paper"},
    "P2.4.13":  {"fr": "Papier adhésif",                    "en": "Adhesive paper"},
    "P2.5":     {"fr": "Papiers faits main",                "en": "Hand-made papers"},
    "P2.6":     {"fr": "Papier tissue",                     "en": "Tissue paper"},

    "P3":       {"fr": "Carton",                            "en": "Paperboard"},
    "P3.1":     {"fr": "Carton non couché",                 "en": "Uncoated paperboard"},
    "P3.2":     {"fr": "Carton couché",                     "en": "Coated paperboard"},
    "P3.3":     {"fr": "Carton comprimé",                   "en": "Pressboard"},
    "P3.4":     {"fr": "Stratifiés de carton",              "en": "Paperboard laminates"},
    "P3.4.1":   {"fr": "Stratifiés haute pression",         "en": "High Pressure Laminates (HPL)"},
    "P3.4.2":   {"fr": "Stratifiés basse pression",         "en": "Low Pressure Laminates (LPL)"},
    "P3.4.3":   {"fr": "Stratifiés pression continue",      "en": "Continuous Pressure Laminates (CPL)"},
    "P3.5":     {"fr": "Carton métallisé",                  "en": "Metalized paperboard"},
    "P3.6":     {"fr": "Carton crêpé",                      "en": "Crepe paperboard"},
    "P3.7":     {"fr": "Carton alvéolaire",                 "en": "Honeycomb paperboard"},

    "P4":       {"fr": "Papier et carton ondulés",          "en": "Corrugated paper and paperboard"},
    "P4.1":     {"fr": "Couverture",                        "en": "Linerboard"},
    "P4.1.1":   {"fr": "Kraftliner",                        "en": "Kraftliner"},
    "P4.1.2":   {"fr": "Testliner",                         "en": "Testliner"},
    "P4.2":     {"fr": "Cannelure",                         "en": "Fluting"},
    "P4.3":     {"fr": "Carton ondulé",                     "en": "Corrugated fibreboard"},

    "P5":       {"fr": "Emballages de pâte et de papier",   "en": "Packaging and wrappings of pulp and paper"},
    "P5.1":     {"fr": "Emballage carton",                  "en": "Cardboard packaging"},
    "P5.2":     {"fr": "Emballage ondulé",                  "en": "Corrugated packaging"},
    "P5.3":     {"fr": "Sacs et sachets papier",            "en": "Sacks and bags of paper"},
    "P5.4":     {"fr": "Papier d'emballage alimentaire",    "en": "Food wrapping paper"},
    "P5.5":     {"fr": "Briques boisson et liquides alimentaires", "en": "Carton pack for beverages and liquid food"},
    "P5.6":     {"fr": "Pâte et fibres moulées",            "en": "Moulded pulp and fibre materials"},
    "P5.7":     {"fr": "Boîtiers et pochettes de disques optiques", "en": "Optical disc packaging and covers"},
    "P5.8":     {"fr": "Autres produits d'emballage",       "en": "Other wrapping related products"},

    "P6":       {"fr": "Produits d'hygiène en pâte et papier", "en": "Household and sanitary pulp and paper products"},
    "P6.1":     {"fr": "Essuyages et essuie-tout",          "en": "Cleaning tissues and paper towels"},
    "P6.2":     {"fr": "Mouchoirs et lingettes",            "en": "Facial tissues and refreshing tissues"},
    "P6.3":     {"fr": "Serviettes de table",               "en": "Napkins / serviettes"},
    "P6.4":     {"fr": "Papier toilette",                   "en": "Toilet paper / bathroom tissue"},
    "P6.5":     {"fr": "Produits d'hygiène",                "en": "Sanitary / hygiene products"},
    "P6.6":     {"fr": "Nappes",                            "en": "Tablecloths"},
    "P6.7":     {"fr": "Vaisselle",                         "en": "Dinnerware"},
    "P6.8":     {"fr": "Consommables médicaux en papier",   "en": "Medical supplies made of pulp/paper"},

    "P7":       {"fr": "Articles de papeterie",             "en": "Stationery of paper (printed and unprinted)"},
    "P7.1":     {"fr": "Cahiers",                           "en": "Notebooks"},
    "P7.2":     {"fr": "Blocs",                             "en": "Pads"},
    "P7.3":     {"fr": "Chemises et dossiers",              "en": "File folders"},
    "P7.4":     {"fr": "Papier thermique en bobine",        "en": "Rolled thermal paper"},
    "P7.5":     {"fr": "Cartes postales et de vœux",        "en": "Post and greeting cards"},
    "P7.6":     {"fr": "Enveloppes",                        "en": "Envelopes"},
    "P7.7":     {"fr": "Papiers gommés",                    "en": "Gummed papers"},
    "P7.8":     {"fr": "Étiquettes adhésives",              "en": "Adhesive labels"},
    "P7.9":     {"fr": "Transferts",                        "en": "Transfers"},
    "P7.10":    {"fr": "Timbres-poste",                     "en": "Postage stamps"},

    "P8":       {"fr": "Imprimés",                          "en": "Printed materials"},
    "P8.1":     {"fr": "Livres",                            "en": "Books"},
    "P8.2":     {"fr": "Magazines",                         "en": "Magazines"},
    "P8.3":     {"fr": "Journaux",                          "en": "Newspaper"},
    "P8.4":     {"fr": "Supports publicitaires",            "en": "Advertising materials"},
    "P8.5":     {"fr": "Cartes de visite",                  "en": "Business cards"},
    "P8.6":     {"fr": "Calendriers, agendas et organiseurs", "en": "Calendars, diaries and organisers"},
    "P8.7":     {"fr": "Jouets et jeux en papier",          "en": "Toys and games made with paper"},
    "P8.8":     {"fr": "Papiers peints",                    "en": "Wallpapers"},
    "P8.9":     {"fr": "Étiquettes volantes",               "en": "Tags"},
    "P8.10":    {"fr": "Étiquettes non adhésives",          "en": "Non-adhesive labels"},

    "P9":       {"fr": "Mandrins, bobines et rouleaux",     "en": "Bobbins, spools, rolls and similar"},
    "P9.1":     {"fr": "Mandrins et bobines semi-finis",    "en": "Semi-finished bobbins, spools, rolls and similar"},
    "P9.2":     {"fr": "Mandrins et bobines imprimés et finis", "en": "Printed and finished bobbins, spools, rolls and similar"},

    "P10":      {"fr": "Autres produits en pâte et papier", "en": "Other manufactured pulp and paper products"},
    "P10.1":    {"fr": "Plaques de plâtre",                 "en": "Plasterboard"},
    "P10.2":    {"fr": "Cercueils en carton",               "en": "Cardboard coffins"},
    "P10.3":    {"fr": "Mobilier en carton",                "en": "Cardboard furniture"},
    "P10.4":    {"fr": "Éléments de mobilier en carton",    "en": "Cardboard parts of furniture"},
}

# Statut lu sur la base publique FSC au moment du contrôle. C'est la « preuve
# de contrôle des certificats fournisseurs » que demande l'auditeur CoC.
FSC_STATUTS_BASE = {
    "valide":      "Valide",
    "suspendu":    "Suspendu",
    "expire":      "Expiré",
    "retire":      "Retiré",
    "introuvable": "Introuvable",
}
# Fiche du Référentiel RSE sur laquelle sont tagués les certificats FSC déposés
# dans Ressources fournisseurs. Identifiée par son slug, jamais par son id.
FSC_FICHE_SLUG = os.getenv("FSC_FICHE_SLUG", "fsc")
# Page de recherche publique ouverte depuis le contrôle d'un fournisseur.
FSC_BASE_RECHERCHE_URL = os.getenv("FSC_BASE_RECHERCHE_URL", "https://search.fsc.org/en/")
# Un certificat qui expire dans moins de N jours passe en « à renouveler ».
FSC_ALERTE_JOURS = int(os.getenv("FSC_ALERTE_JOURS", "60"))
# Qui porte la chaîne de contrôle : nom(s) figurant au visa des pièces d'audit
# (déclaration de contrôle des certificats fournisseurs). Jamais en dur dans un
# template : c'est une donnée d'entreprise, elle vit ici.
FSC_RESPONSABLES_COC = os.getenv(
    "FSC_RESPONSABLES_COC",
    "Fatiha Mehdi et Eugène Leconte, responsables de la chaîne de contrôle",
)
# Un contrôle sur la base FSC plus vieux que N jours est signalé à refaire.
FSC_CONTROLE_VALIDITE_JOURS = int(os.getenv("FSC_CONTROLE_VALIDITE_JOURS", "365"))
# Lecture des certificats : les motifs d'abord (gratuits, instantanés) ; l'IA
# seulement pour un scan ou une photo, où il n'y a aucun texte à lire.
FSC_LECTURE_IA_ACTIVE = os.getenv("FSC_LECTURE_IA_ACTIVE", "1") not in ("0", "false", "False")
FSC_LECTURE_IA_MODELE = os.getenv(
    "FSC_LECTURE_IA_MODELE",
    os.getenv("DEVIS_IA_MODELE", "claude-sonnet-5-5"),
)

# ─── FSC — registres de chaîne de contrôle (FSC-STD-40-004 V3-1) ───────
# Allégations portées par un document d'achat ou de vente. Liste FERMÉE :
# FSC-STD-40-004 n'en connaît pas d'autres, et « aucune » en fait partie —
# une réception non certifiée s'inscrit au registre, elle ne s'en absente pas.
# `pct` : l'allégation porte un pourcentage. `label` : ce claim autorise-t-il
# le label FSC sur le produit vendu (FSC-STD-50-001 V2-1) ; None = ça dépend du
# pourcentage, comparé à FSC_SEUIL_LABEL_PCT.
FSC_ALLEGATIONS = {
    "fsc_100":             {"libelle": "FSC 100 %",           "pct": False, "label": True},
    "fsc_mix_credit":      {"libelle": "FSC Mix Crédit",      "pct": False, "label": True},
    "fsc_mix_pct":         {"libelle": "FSC Mix x %",         "pct": True,  "label": None},
    "fsc_recycled_credit": {"libelle": "FSC Recycled Crédit", "pct": False, "label": True},
    "fsc_recycled_pct":    {"libelle": "FSC Recycled x %",    "pct": True,  "label": None},
    "fsc_controlled_wood": {"libelle": "FSC Controlled Wood", "pct": False, "label": False},
    "aucune":              {"libelle": "Aucune allégation",   "pct": False, "label": False},
}

# Ce qu'une allégation exige du CERTIFICAT du fournisseur, en familles de
# `FSC_CLAIMS_PORTEE`. Un fournisseur ne revendique sur son BL que ce que la
# portée de son certificat couvre : « FSC Mix x % » demande une portée FSC Mix,
# « FSC Mix Crédit » une portée FSC Mix Crédit — ce ne sont pas la même ligne de
# certificat, et les confondre est exactement ce que l'auditeur cherche.
# Controlled Wood et « aucune » n'y figurent pas : ce ne sont pas des
# allégations revendicables, elles sont refusées avant ce contrôle.
FSC_ALLEGATION_PORTEE = {
    "fsc_100":             "fsc_100",
    "fsc_mix_credit":      "fsc_mix_credit",
    "fsc_mix_pct":         "fsc_mix",
    "fsc_recycled_credit": "fsc_recycled",
    "fsc_recycled_pct":    "fsc_recycled",
}
# Projection de l'allégation du registre (vocabulaire FSC-STD-40-004, celui des
# documents d'achat) vers le claim porté par la matière en production
# (`FSC_CLAIM_LABELS`, celui des dossiers et des bobines). Les deux ne se
# recouvrent pas : le registre distingue le crédit du pourcentage, la production
# ne connaît que « FSC Mix ». Le pourcentage reste sur la ligne de registre, qui
# est la pièce d'origine ; la bobine n'en porte pas.
# Tout ce qui n'est pas dans cette table vaut `non_fsc`, Controlled Wood compris.
FSC_ALLEGATION_VERS_CLAIM = {
    "fsc_100":             "fsc_100",
    "fsc_mix_credit":      "fsc_mix_credit",
    "fsc_mix_pct":         "fsc_mix",
    "fsc_recycled_credit": "fsc_recycled",
    "fsc_recycled_pct":    "fsc_recycled",
}
FSC_SEUIL_LABEL_PCT = float(os.getenv("FSC_SEUIL_LABEL_PCT", "70"))
# Types d'article RVGI (ceux de la ligne d'ACHAT, `cdf_ligne.type`) qui entrent
# au registre des approvisionnements. Alignés sur reception_rvgi.PERIMETRE :
# 3 complexe, 4 glassine, 5 vélin, 6 couché, 7 thermique, 8 synthétique.
FSC_TYPES_REGISTRE = (3, 4, 5, 6, 7, 8)
# Le synthétique est laizé mais n'est pas d'origine forestière : il entre au
# registre, avec la mention, parce que l'auditeur veut voir la question tranchée.
FSC_TYPES_NON_FORESTIERS = (8,)
# Pièces fournisseur attachables à une réception.
RECEPTION_TYPES_DOCUMENT = {"bl": "BL fournisseur", "facture": "Facture fournisseur"}
RECEPTION_DOCUMENT_EXTENSIONS = (".pdf", ".jpg", ".jpeg", ".png")
RECEPTION_DOCUMENT_TAILLE_MAX = int(os.getenv("RECEPTION_DOCUMENT_TAILLE_MAX", str(15 * 1024 * 1024)))
RECEPTION_DOCUMENTS_DIR = os.path.join(UPLOADS_ROOT, "receptions")
os.makedirs(RECEPTION_DOCUMENTS_DIR, exist_ok=True)
# Pièces jointes à un départ MyExpé (programmé ou validé), pour archivage.
DEPART_TYPES_DOCUMENT = {"bl": "BL", "facture": "Facture transporteur", "autre": "Autre"}
DEPART_DOCUMENT_EXTENSIONS = (".pdf", ".jpg", ".jpeg", ".png")
DEPART_DOCUMENT_TAILLE_MAX = int(os.getenv("DEPART_DOCUMENT_TAILLE_MAX", str(15 * 1024 * 1024)))
DEPART_DOCUMENTS_DIR = os.path.join(UPLOADS_ROOT, "departs")
os.makedirs(DEPART_DOCUMENTS_DIR, exist_ok=True)
# Étiquette posée sur la bobine à la réception (règle d'identification SIFA).
FSC_ETIQUETTES = {"verte": "Verte — matière FSC", "orange": "Orange — matière non FSC"}
# Conservation réglementaire des enregistrements de chaîne de contrôle.
FSC_CONSERVATION_ANNEES = int(os.getenv("FSC_CONSERVATION_ANNEES", "5"))

# Motifs d'un départ NON rattaché à un dossier de fabrication.
#
# Toutes les expéditions ne sortent pas d'une production : on expédie du stock
# ancien, de la sous-traitance, des échantillons, des palettes vides. Ces
# départs-là n'ont pas de dossier, et c'est normal.
#
# Ce qui ne l'est pas, c'est de ne pas savoir lequel est lequel. Une case
# « pas lié à une production » sans motif produit deux mille lignes muettes
# dont un auditeur ne peut rien tirer. Avec un motif, chaque ligne se défend
# seule — et si « autre » domine, c'est que cette liste est incomplète.
EXPE_MOTIFS_SANS_DOSSIER = {
    "stock_ancien":   "Stock ancien — production antérieure au suivi",
    "sous_traitance": "Sous-traitance / façonnage extérieur",
    "negoce":         "Négoce — produit fini acheté",
    "echantillon":    "Échantillon, présérie ou maquette",
    "retour_client":  "Retour ou réexpédition client",
    "non_marchandise": "Envoi non marchand (palettes vides, matériel, documents)",
    "autre":          "Autre (préciser)",
}
# Seul motif qui exige une justification écrite : sans elle, « autre » ne dit
# rien de plus que la case à cocher qu'il est censé qualifier.
EXPE_MOTIF_SANS_DOSSIER_NOTE_REQUISE = ("autre",)

ROLES_PROD  = {ROLE_DIRECTION, ROLE_FABRICATION, ROLE_EXPEDITION, ROLE_COMMERCIAL, ROLE_SUPERADMIN} | ROLES_ADMINISTRATION_ALL
ROLES_COMPTA = {ROLE_DIRECTION, ROLE_COMPTABILITE, ROLE_SUPERADMIN}
# Espace Réunions (/reunions, écoute) : direction, administration, superadmin.
# Les points de production de MyProd (onglet Actions) restent ouverts à ROLES_PROD.
ROLES_REUNIONS = set(ROLES_ADMIN)
# MyRH (suivi des nouveaux employés) : au lancement, les mêmes rôles que
# MyCompta, où l'Outil RH vivait. Réglable ensuite dans Paramètres › Accès.
ROLES_MYRH = set(ROLES_COMPTA)
ROLES_EXPE = {ROLE_DIRECTION, ROLE_EXPEDITION, ROLE_LOGISTIQUE, ROLE_COMMERCIAL, ROLE_SUPERADMIN} | ROLES_ADMINISTRATION_ALL
ROLES_EXPE_WRITE = {ROLE_DIRECTION, ROLE_EXPEDITION, ROLE_SUPERADMIN} | ROLES_ADMINISTRATION_ALL

# Lecture de l'ERP (/erp, /api/erp, sélecteurs de rattachement /api/rvgi).
# `ROLES_ADMIN` plus l'expédition : un expéditeur doit pouvoir retrouver le BL
# et la commande qu'il expédie, sinon il saisit un numéro à la main sans que
# rien ne le rattache. Le miroir est ouvert en lecture seule — élargir ce
# périmètre ne donne aucun droit d'écriture sur RVGI.
ROLES_ERP = ROLES_ADMIN | {ROLE_EXPEDITION}

# ADV (/adv) : le tableau de bord du carnet de commandes, côté administration
# des ventes. Trois cercles (décision du 26/11/2026) :
# - ROLES_ADV : l'administration et la direction PILOTENT — ordre de la Prépa,
#   urgences, jour de prépa, forçages, repiquage, mise en forme ;
# - ROLES_ADV_PREPA : qui passe une préparation « prête » (ADV, logistique,
#   expédition) ;
# - ROLES_ADV_CARNET : qui CONSULTE le carnet (onglet Commandes) — l'ADV, les
#   commerciaux et l'expédition.
# ROLES_ADV_LECTURE ouvre l'appli : tout rôle d'un des trois cercles. La
# logistique n'a que l'onglet Prépa ; un commercial voit tout sans rien changer.
ROLES_ADV = set(ROLES_ADMIN)
ROLES_ADV_PREPA = ROLES_ADV | {ROLE_LOGISTIQUE, ROLE_EXPEDITION}
ROLES_ADV_CARNET = ROLES_ADV | {ROLE_COMMERCIAL, ROLE_EXPEDITION}
ROLES_ADV_LECTURE = ROLES_ADV_PREPA | ROLES_ADV_CARNET
# Rôles qui ouvrent l'appli sans en suivre les échéances : pas de bulle rouge
# sur la tuile du portail (décision du 07/12/2026 : l'administration
# technique n'est pas alertée des commandes en retard).
ROLES_ADV_SANS_BULLE = {ROLE_ADMINISTRATION_TECHNIQUE}
# Comptes à qui une commande peut être rattachée (« Qui suit quoi », « Suivie
# par ») : l'administration des ventes seule. La direction règle, elle ne suit
# pas (décision du 24/12/2026).
ROLES_ADV_SUIVI = {ROLE_ADMINISTRATION, ROLE_ADMINISTRATION_VENTES}

# MyAO (appels d'offre fournisseurs, prospects). Décision du 18/12/2026 :
# ouvert à l'administration technique, pas à l'ADV.
ROLES_AO = frozenset({ROLE_SUPERADMIN, ROLE_DIRECTION, ROLE_ADMINISTRATION_TECHNIQUE})

# État d'un outil de l'atelier (MyProd › Outils). Décision du 08/12/2026 :
# pas d'échelle d'usure, un outil est valide sauf signalé HS — depuis
# SaisieProd (outil en place, ou démonté d'un changement) ou sa fiche MyProd. Le HS se
# lève depuis MyProd seulement (OUTIL_REMISE). Clé, libellé, ton (TONS_ETAT).
ETAT_VALIDE = "valide"
ETAT_HS = "hs"
OUTIL_ETATS = (
    (ETAT_VALIDE, "Valide", "neutre"),
    (ETAT_HS, "HS", "danger"),
)
OUTIL_REMISE = ("remis", "Remettre en service")
# Un commentaire RVGI qui commence par ce motif (« HS au 11/12/2025 ») est
# rappelé à côté de l'état, sans valoir signalement MySifa (09/12/2026).
OUTIL_RVGI_HS_MOTIF = os.getenv("OUTIL_RVGI_HS_MOTIF", r"^\s*hs\b")
# Outil signalé HS : un email part tout de suite (décision du 11/12/2026 pour
# les plaques, du 23/12/2026 pour les clichés).
# Natures concernées (clés de outil_types, séparées par des virgules), à qui
# il part, et la boîte qui l'envoie : celle de la production. Vide = coupé.
OUTIL_HS_EMAIL_NATURES = [c.strip() for c in os.getenv("OUTIL_HS_EMAIL_NATURES", "plaque,cliche").split(",") if c.strip()]
OUTIL_HS_EMAIL_A = [a.strip() for a in os.getenv("OUTIL_HS_EMAIL_A", "fmehdi@sifa.pro,laboratoire@sifa.pro").split(",") if a.strip()]
OUTIL_HS_EMAIL_DE = os.getenv("OUTIL_HS_EMAIL_DE", "production@sifa.pro")


def outil_etats() -> list:
    """Les états d'outil."""
    return [{"cle": c, "label": l, "ton": t} for c, l, t in OUTIL_ETATS]


# Les cinq étapes de la chaîne d'une ligne de commande, dans l'ordre où elles
# se franchissent, et les quatre états qu'une étape peut prendre.
ADV_ETAPES = (
    ("bat", "BAT"),
    ("prod", "Prod"),
    ("stock", "Stock"),
    ("prepa", "Prépa"),
    ("depart", "Expé"),
)
ADV_ETATS = (
    ("oui", "Oui"),
    ("en_cours", "En cours"),
    ("non", "Non"),
    ("sans_objet", "Sans objet"),
    # Stock seulement, calculé jamais fixé à la main : production terminée
    # pour toute la ligne mais pas entrée dans MyStock (part directement).
    ("probable", "Probable"),
)
ADV_PREPA_STATUTS = (
    ("a_preparer", "À préparer"),
    ("en_cours", "En cours"),
    ("prete", "Prête"),
)
# L'onglet Prépa montre ce qui part dans les N prochains jours, retards compris.
ADV_PREPA_HORIZON_JOURS = int(os.getenv("ADV_PREPA_HORIZON_JOURS", "21"))
# Stock « probable » : part du reste à livrer que la production terminée doit
# couvrir (étiquettes de fin de prod) pour qu'on la juge préparable sans
# entrée MyStock. 0.95 = la gâche d'un tirage ne bloque pas la ligne.
ADV_STOCK_PROBABLE_COUVERTURE = float(os.getenv("ADV_STOCK_PROBABLE_COUVERTURE", "0.95"))
# Une préparation préparable devient urgente quand son expédition tombe dans
# ce nombre de jours (0 = aujourd'hui, 1 = demain), retards compris. S'ajoute
# aux lignes marquées « urgente » par l'ADV (table adv_urgences).
ADV_PREPA_URGENCE_JOURS = int(os.getenv("ADV_PREPA_URGENCE_JOURS", "1"))

# Mise en forme conditionnelle du carnet ADV (règles en base, table
# adv_mises_en_forme). Ce qui peut être coloré, comment on compare, et avec
# quelles couleurs — les tons du thème, jamais une couleur en dur.
# (clé, libellé, type) ; les étapes de la chaîne s'ajoutent en « etape_<clé> ».
ADV_MEF_COLONNES = (
    ("commande", "Commande", "texte"),
    ("client", "Client", "texte"),
    ("suivi", "ADV", "texte"),
    ("article", "Article", "texte"),
    ("qte", "Commandé", "nombre"),
    ("stock", "En stock", "nombre"),
    ("a_fabriquer", "À fabriquer", "nombre"),
    ("expedition", "Expédition", "date"),
    ("livraison", "Livraison", "date"),
    ("fin_prod", "Fin de prod", "date"),
) + tuple(("etape_" + k, v, "etat") for k, v in ADV_ETAPES) + (
    # Pas une colonne du carnet : la dernière info de suivi de la ligne, pour
    # « si Info de suivi n'est pas vide, colorer la ligne ».
    ("info", "Info de suivi", "texte"),
)
ADV_MEF_OPERATEURS = {
    "nombre": (("gt", ">"), ("ge", "≥"), ("lt", "<"), ("le", "≤"), ("eq", "="), ("ne", "≠"),
               ("vide", "est vide"), ("non_vide", "n'est pas vide")),
    "date": (("lt", "avant le"), ("le", "au plus tard le"), ("gt", "après le"), ("ge", "à partir du"),
             ("eq", "le"), ("vide", "est vide"), ("non_vide", "n'est pas vide")),
    "texte": (("contient", "contient"), ("eq", "est"), ("commence", "commence par"),
              ("vide", "est vide"), ("non_vide", "n'est pas vide")),
    "etat": (("eq", "est"), ("ne", "n'est pas")),
}
# À quoi on compare : une valeur saisie, une autre colonne du même type, ou —
# pour une date — aujourd'hui décalé de N jours.
ADV_MEF_CIBLES = (("valeur", "une valeur"), ("colonne", "une autre colonne"),
                  ("aujourdhui", "aujourd'hui ± jours"))
ADV_MEF_TONS = (("danger", "Rouge"), ("warn", "Orange"), ("ok", "Vert"),
                ("accent", "Bleu"), ("neutre", "Gris"))
# Palette élargie : une teinte (angle et saturation OKLCH) x une nuance x un
# rendu. Les tons ci-dessus suivent la palette du thème ; ceux-ci gardent leur
# teinte, et leur clarté suit le mode clair / sombre (mysifa_adv.css). Le ton
# d'une règle s'écrit « <teinte>-<nuance> » : rouge-2, vert-1…
ADV_MEF_TEINTES = (
    ("rouge", "Rouge", 25, 0.19), ("orange", "Orange", 50, 0.17),
    ("ambre", "Ambre", 75, 0.16), ("jaune", "Jaune", 98, 0.16),
    ("citron", "Vert citron", 125, 0.17), ("vert", "Vert", 150, 0.16),
    ("emeraude", "Émeraude", 170, 0.13), ("turquoise", "Turquoise", 195, 0.12),
    ("ciel", "Bleu ciel", 230, 0.13), ("bleu", "Bleu", 262, 0.17),
    ("indigo", "Indigo", 285, 0.17), ("violet", "Violet", 305, 0.17),
    ("rose", "Rose", 345, 0.17), ("gris", "Gris", 260, 0.0),
)
ADV_MEF_NUANCES = (("1", "Pâle"), ("2", "Moyen"), ("3", "Soutenu"))
ADV_MEF_RENDUS = (("fond", "Pastille"), ("texte", "Texte coloré"))
ADV_MEF_MAX_REGLES = 40

# Type de poste (machines.type), réglé dans Paramètres › Machines : la logique
# lit le type, jamais le nom de la machine (app/services/machines_type.py).
MACHINE_TYPES = (
    ("impression", "Impression"),
    ("repiquage", "Repiquage"),
)
# Statut du repiquage d'une ligne de commande, réglable par l'ADV (adv_repiquages).
ADV_REPIQUAGE_STATUTS = (
    ("a_faire", "À faire"),
    ("en_cours", "En cours"),
    ("termine", "Terminé"),
)

# Nouvel ERP (remplaçant de RVGI), servi sur son propre sous-domaine par le
# middleware `router_hote_erp` de main.py : une requête dont le Host figure dans
# ERP2_HOSTS est servie sous ERP2_PREFIXE. En construction, sans données réelles :
# réservé au super administrateur. Feuille de route : docs/erp/ROADMAP.md.
ERP2_HOSTS = frozenset(
    h.strip().lower()
    for h in os.getenv("ERP2_HOSTS", "erp.mysifa.com,erp-v1.mysifa.com,erp.localhost").split(",")
    if h.strip()
)
ERP2_PREFIXE = "/_erp"
ROLES_ERP2 = {ROLE_SUPERADMIN}
# Lecture des documents fournisseurs (BL, factures) déposés dans l'ERP.
ERP2_DOC_IA_MODELE = os.getenv("ERP2_DOC_IA_MODELE", "claude-sonnet-5-5")
ERP2_DOC_MAX_OCTETS = int(os.getenv("ERP2_DOC_MAX_OCTETS", str(15 * 1024 * 1024)))
# Tuile portail « Coûts matières » (/pricing) — Direction et super admin uniquement
ROLES_PRICING = {ROLE_DIRECTION, ROLE_SUPERADMIN}
ROLES_PRICING_WRITE = ROLES_PRICING
ROLES_DEVIS = ROLES_PRICING  # alias rétrocompat
# Administration des ventes : la liste des matières, pour corriger un prix
# d'achat, et rien d'autre. Ni produits, ni fournisseurs, ni paramétrage : coûts
# au m², transport, taxes et marges restent à la Direction. Le serveur filtre
# les routes et les champs (`_prix_achat_seul` de app/routers/pricing.py).
ROLES_PRICING_PRIX_ACHAT = {ROLE_ADMINISTRATION_VENTES}
ROLES_PLANNING_VIEW = {
    ROLE_DIRECTION,
    ROLE_FABRICATION,
    ROLE_EXPEDITION,
    ROLE_COMMERCIAL,
    ROLE_COMPTABILITE,
    ROLE_LOGISTIQUE,
    ROLE_SUPERADMIN,
} | ROLES_ADMINISTRATION_ALL
# MyProd : tuile portail pour la compta et la logistique, accès limité au planning production (lecture seule côté UI/API).
ROLES_PROD_COMPTA_PLANNING = {ROLE_COMPTABILITE, ROLE_LOGISTIQUE}
# ─── Accès aux sections de Paramètres ─────────────────────────────
# Chaque section peut être ouverte indépendamment aux rôles listés.
# Direction et superadmin voient tout ; les rôles techniques (admin
# technique, admin ventes, comptabilité) voient un sous-ensemble.

# Sections réservées direction + superadmin uniquement.
ROLES_SETTINGS_ACCESS        = {ROLE_DIRECTION, ROLE_SUPERADMIN}
ROLES_SETTINGS_COMMUNICATION = {ROLE_DIRECTION, ROLE_SUPERADMIN}
ROLES_SETTINGS_AUDIT_FULL    = {ROLE_DIRECTION, ROLE_SUPERADMIN}
ROLES_SETTINGS_PRINT_FULL    = {ROLE_DIRECTION, ROLE_SUPERADMIN}

# Fabrication + Logistique : direction, superadmin, administration technique.
ROLES_SETTINGS_FABRICATION = {ROLE_DIRECTION, ROLE_SUPERADMIN, ROLE_ADMINISTRATION_TECHNIQUE}
ROLES_SETTINGS_LOGISTIQUE  = {ROLE_DIRECTION, ROLE_SUPERADMIN, ROLE_ADMINISTRATION_TECHNIQUE}

# Contacts : les 3 rôles administration + comptabilité.
ROLES_SETTINGS_CONTACTS = {ROLE_DIRECTION, ROLE_SUPERADMIN, ROLE_COMPTABILITE} | ROLES_ADMINISTRATION_ALL

# Imprimantes + Registre FSC : mêmes rôles que Contacts. Regroupés dans une
# section « Outils » côté UI pour les rôles techniques (direction/superadmin
# les voient depuis Impression & déploiement / Audit & qualité).
ROLES_SETTINGS_PRINTERS = {ROLE_DIRECTION, ROLE_SUPERADMIN, ROLE_COMPTABILITE} | ROLES_ADMINISTRATION_ALL
ROLES_SETTINGS_FSC      = {ROLE_DIRECTION, ROLE_SUPERADMIN, ROLE_COMPTABILITE} | ROLES_ADMINISTRATION_ALL

# Traceur de traçabilité (MyProd → Traçabilité → Traceur). Volontairement plus
# fermé que ROLES_SETTINGS_FSC : l'outil reconstitue la chaîne complète d'un
# produit, fournisseurs et prix de revient compris. La fabrication garde son
# rapport de traçabilité par dossier (déjà accessible en atelier) mais n'a pas
# besoin de la vue transversale.
ROLES_TRACA_VIEWER = {
    ROLE_SUPERADMIN,
    ROLE_DIRECTION,
    ROLE_ADMINISTRATION_VENTES,
    ROLE_ADMINISTRATION_TECHNIQUE,
}

# Code de licence FSC de SIFA — celui qui doit figurer sur TOUT document de
# vente portant un claim (facture et/ou BL). Il n'est volontairement pas codé
# en dur : renseigné par variable d'environnement FSC_LICENCE_SIFA, il reste
# vide tant qu'il n'a pas été saisi, et l'API le signale comme un écart plutôt
# que d'imprimer un numéro faux — ce qui serait pire que pas de numéro du tout.
FSC_LICENCE_SIFA = os.getenv("FSC_LICENCE_SIFA", "").strip()

# Négoce FSC — réception de produit fini certifié (A1) et rattachement d'une
# livraison directe partenaire → client (A2).
# Volontairement plus étroit que ROLES_STOCK : ces saisies engagent un claim
# FSC opposable à un auditeur, ce n'est pas de la manutention de stock.
# `fabrication` en est exclu (l'atelier ne réceptionne pas d'achat négoce) et
# `commercial` aussi (lecture seule sur le stock).
ROLES_FSC_NEGOCE_WRITE = {
    ROLE_SUPERADMIN,
    ROLE_DIRECTION,
    ROLE_LOGISTIQUE,
    ROLE_EXPEDITION,
} | ROLES_ADMINISTRATION_ALL

# Union : rôles autorisés à ouvrir /settings (au moins une section accessible).
ROLES_SETTINGS = (
    ROLES_SETTINGS_ACCESS
    | ROLES_SETTINGS_COMMUNICATION
    | ROLES_SETTINGS_AUDIT_FULL
    | ROLES_SETTINGS_PRINT_FULL
    | ROLES_SETTINGS_FABRICATION
    | ROLES_SETTINGS_LOGISTIQUE
    | ROLES_SETTINGS_CONTACTS
    | ROLES_SETTINGS_PRINTERS
    | ROLES_SETTINGS_FSC
)

# Accueil des Paramètres, ligne « Ouverts récemment » : 4 derniers onglets
# ouverts par l'utilisateur (table settings_recents). Tant que son historique
# en compte moins de 4, la ligne est complétée par cette liste, dans l'ordre,
# en sautant les onglets qu'il ne peut pas ouvrir.
SETTINGS_RECENTS_NOMBRE = 4
SETTINGS_RECENTS_DEFAUT = {
    ROLE_SUPERADMIN:               ["users", "machines", "updates", "promote"],
    ROLE_DIRECTION:                ["users", "machines", "coherence", "fournisseurs"],
    ROLE_ADMINISTRATION_TECHNIQUE: ["machines", "operations", "emplacements", "laizes"],
    ROLE_COMPTABILITE:             ["fournisseurs", "clients", "printers", "fsc"],
}
SETTINGS_RECENTS_DEFAUT_AUTRES = ["users", "fournisseurs", "clients", "printers"]

# ─── Gestionnaire de tâches : accès par défaut ────────────────────
# Valeur de repli uniquement. L'accès réel est piloté par la matrice
# database-driven (role_access_defaults / user_access_overrides) : c'est elle
# qu'on édite dans Paramètres pour ouvrir /taches à un service, sans toucher au
# code ni redéployer. Cette constante ne sert que si la matrice est vide (base
# neuve, instance Kernse avant seed).
ROLES_TACHES = {ROLE_DIRECTION, ROLE_SUPERADMIN}

# Applications dont l'accès peut être surchargé par utilisateur (hors Paramètres : accès géré par ROLES_SETTINGS_*).
ACCESS_OVERRIDABLE_APPS = frozenset({"prod", "planning", "planning_rh", "stock", "compta", "myrh", "expe", "pricing"})

# ─── Contrôle d'accès database-driven (migration 184) ────────────
# 4 niveaux ordinaux — admin >= write >= read >= none. Utilisé partout où le
# code testait auparavant `role in ROLES_STOCK` etc. Voir user_can() dans
# services/auth_service.py. La granularité est (app, module) : module_id
# vaut '_app' pour l'accès général à l'appli, sinon nom d'onglet.
ACCESS_LEVELS = ("none", "read", "write", "admin")
LEVEL_ORDER = {"none": 0, "read": 1, "write": 2, "admin": 3}
LEVEL_LABELS = {
    "none": "Aucun accès",
    "read": "Lecture",
    "write": "Écriture",
    "admin": "Admin (actions sensibles)",
}

# Catalogue des applications et de leurs sous-modules (onglets). Édité ici,
# lu partout : matrice d'accès, référentiel rôles, endpoints Paramètres,
# helper user_can. Ordre = ordre d'affichage dans la matrice. `modules` vide
# = une seule vue, pas de granularité de sous-module possible.
APPS_CATALOG = [
    {"id": "prod", "label": "MyProd", "modules": [
        {"id": "production", "label": "Production"},
        {"id": "traceabilite", "label": "Traçabilité"},
        {"id": "rentabilite", "label": "Rentabilité"},
        {"id": "of", "label": "Fiches + OF"},
    ]},
    {"id": "planning", "label": "Planning machine", "modules": []},
    {"id": "planning_rh", "label": "Planning RH", "modules": [
        {"id": "atelier", "label": "Planning atelier"},
        {"id": "conges", "label": "Congés / RH"},
    ]},
    {"id": "stock", "label": "MyStock", "modules": [
        {"id": "dashboard", "label": "Tableau de bord"},
        {"id": "produits-finis", "label": "Produits finis"},
        {"id": "matieres", "label": "Matières premières"},
        {"id": "inventaire", "label": "Inventaire produit"},
        {"id": "matieres-inventaire", "label": "Inventaire matière"},
        {"id": "reception", "label": "Réception matière"},
        {"id": "traca", "label": "Étiquettes traça"},
        {"id": "historique", "label": "Historique mouvements"},
        {"id": "plan-entrepot", "label": "Plan entrepôt"},
        {"id": "negoce", "label": "Produits de négoce"},
        {"id": "referentiel", "label": "Référentiel"},
        {"id": "monitoring", "label": "Monitoring"},
        {"id": "valorisation", "label": "Valorisation"},
    ]},
    {"id": "compta", "label": "MyCompta", "modules": [
        {"id": "factor", "label": "Factor"},
        {"id": "acheteurs", "label": "Acheteurs"},
        {"id": "comptes", "label": "Comptes"},
        {"id": "banques", "label": "Banques"},
        {"id": "cession", "label": "Cession"},
        {"id": "paie", "label": "Paie"},
    ]},
    {"id": "myrh", "label": "MyRH", "modules": []},
    {"id": "expe", "label": "MyExpé", "modules": [
        {"id": "suivi_departs", "label": "Départs"},
        {"id": "palettes_europe", "label": "Palettes Europe"},
        {"id": "comparateur", "label": "Comparateur tarifs"},
        {"id": "devis", "label": "Devis transporteurs"},
        {"id": "poids", "label": "Calcul poids"},
        {"id": "transporteurs", "label": "Transporteurs"},
        {"id": "prospects", "label": "Prospects"},
    ]},
    {"id": "pricing", "label": "Pricing", "modules": []},
    {"id": "fabrication", "label": "Fabrication (opérateurs)", "modules": []},
    {"id": "qualite", "label": "MyQualité", "modules": [
        {"id": "list", "label": "Non-conformités"},
        {"id": "audits-list", "label": "Audits"},
        {"id": "ressources-list", "label": "Ressources"},
        {"id": "ref-list", "label": "Référentiel"},
    ]},
    {"id": "taches", "label": "Gestionnaire de tâches", "modules": []},
    {"id": "settings", "label": "Paramètres", "modules": []},
]

# Index de recherche rapide : {app_id: {module_id: label}}
_APP_MODULE_INDEX = {}
for _a in APPS_CATALOG:
    _APP_MODULE_INDEX[_a["id"]] = {"_app": _a["label"]}
    for _m in _a.get("modules", []):
        _APP_MODULE_INDEX[_a["id"]][_m["id"]] = _m["label"]


def app_module_label(app_id: str, module_id: str = "_app") -> str:
    """Label lisible d'un couple (app, module) — fallback sur l'id si inconnu."""
    return _APP_MODULE_INDEX.get(app_id, {}).get(module_id) or module_id


def is_known_app_module(app_id: str, module_id: str = "_app") -> bool:
    """True si (app, module) est référencé dans APPS_CATALOG."""
    return module_id in _APP_MODULE_INDEX.get(app_id, {})

# Rôles assignables lors de la création / édition d'utilisateurs (hors super admin).
# Le rôle legacy `administration` n'est plus proposé : le super admin choisit désormais
# explicitement entre `administration_ventes` et `administration_technique`.
ASSIGNABLE_ROLES = frozenset(
    {
        ROLE_FABRICATION,
        ROLE_ADMINISTRATION_VENTES,
        ROLE_ADMINISTRATION_TECHNIQUE,
        ROLE_DIRECTION,
        ROLE_LOGISTIQUE,
        ROLE_COMPTABILITE,
        ROLE_EXPEDITION,
        ROLE_COMMERCIAL,
    }
)


# Libellés lisibles des rôles. Source de vérité : tout écran qui affiche un rôle
# (Paramètres, matrice d'accès, gestionnaire de tâches) lit ce dictionnaire.
ROLE_LABELS = {
    ROLE_DIRECTION:                "Direction",
    ROLE_ADMINISTRATION:           "Administration",
    ROLE_ADMINISTRATION_VENTES:    "Administration des ventes",
    ROLE_ADMINISTRATION_TECHNIQUE: "Administration technique",
    ROLE_FABRICATION:              "Fabrication",
    ROLE_LOGISTIQUE:               "Logistique",
    ROLE_COMPTABILITE:             "Comptabilité",
    ROLE_EXPEDITION:               "Expédition",
    ROLE_COMMERCIAL:               "Commercial",
    ROLE_SUPERADMIN:               "Super admin",
}


def role_label(role: str) -> str:
    """Libellé lisible d'un rôle — repli sur le code brut si inconnu."""
    return ROLE_LABELS.get(role or "", role or "")


ROLES_FABRICATION_APP = {ROLE_FABRICATION, ROLE_DIRECTION, ROLE_SUPERADMIN} | ROLES_ADMINISTRATION_ALL

# ─── Non-conformités : services d'ack ────────────────────────────
# Services qui doivent prendre connaissance d'une NC. Un seul user du service suffit
# à valider pour tout le service (cf. app/routers/qualite.py). Ordre = ordre d'affichage
# dans le tableau et la légende. Voir aussi CSS pill--{key} dans app/web/settings_page.py.
# Le service `encadrement_atelier` n'est PAS un rôle applicatif : il est attribué via
# le flag users.nc_service_override='encadrement_atelier' (indépendant du rôle métier).
NC_ACK_SERVICES = [
    {"key": "administration_ventes",    "label": "Administration des ventes",              "color": "#a78bfa"},
    {"key": "administration_technique", "label": "Administration technique",               "color": "#6366f1"},
    {"key": "encadrement_atelier",      "label": "Chef d'équipe atelier / Resp. technique","color": "#14b8a6"},
    {"key": "expedition",               "label": "Expédition",                             "color": "#f97316"},
    {"key": "commercial",               "label": "Commerciale",                            "color": "#ca8a04"},
]
NC_ACK_SERVICE_KEYS = frozenset(s["key"] for s in NC_ACK_SERVICES)

def nc_service_for_role(role, nc_service_override=None):
    """Retourne la clé du service NC associée à un user.
    - Si `nc_service_override` est renseigné et fait partie des services NC connus, il gagne.
    - Sinon, mapping direct depuis le rôle métier (aucun service pour direction / superadmin
      / comptabilite / logistique / fabrication — ces rôles ne sont pas concernés par l'ack).
    """
    if nc_service_override and nc_service_override in NC_ACK_SERVICE_KEYS:
        return nc_service_override
    mapping = {
        ROLE_ADMINISTRATION:           "administration_ventes",   # legacy → défaut ventes
        ROLE_ADMINISTRATION_VENTES:    "administration_ventes",
        ROLE_ADMINISTRATION_TECHNIQUE: "administration_technique",
        ROLE_EXPEDITION:               "expedition",
        ROLE_COMMERCIAL:               "commercial",
    }
    return mapping.get(role)

# Champs de nc_dossiers dont la modification remet à zéro les acks de tous les services
# (pertinent quand le contenu de fond change et doit être relu). Voir app/routers/qualite.py.
# Non-conformités : une NC dont la dernière étape de suivi date de plus de N jours
# est signalée « à faire avancer » dans la liste (MyQualité).
NC_RELANCE_JOURS = int(os.getenv("NC_RELANCE_JOURS", "7"))

# Non-conformités : une étape de suivi marquée « majeure » peut prévenir par email
# les utilisateurs actifs de ces rôles (MyQualité, case cochée par défaut).
# Non-conformités : modèle qui lit une plainte client (email, PDF, photos) pour
# préremplir une nouvelle NC (app/services/qualite_nc_ia.py).
NC_IA_MODELE = os.getenv("NC_IA_MODELE", "claude-sonnet-5-5")
# Notes produit : modèle qui lit un document importé (email de réclamation,
# PDF, photos) et rédige une note courte de la mémoire produit
# (app/services/savoir_note_ia.py). Même modèle que la lecture de plainte NC.
SAVOIR_NOTE_IA_MODELE = os.getenv("SAVOIR_NOTE_IA_MODELE", NC_IA_MODELE)
NC_ETAPE_MAJEURE_ROLES = tuple(
    r.strip() for r in os.getenv("NC_ETAPE_MAJEURE_ROLES", "direction,administration,administration_ventes,administration_technique").split(",") if r.strip()
)

NC_ACK_RESET_FIELDS = frozenset({
    "titre", "description", "analyse_causes",
    "action_corrective", "action_preventive",
    "gravite", "quantite_concernee",
})

# Planning RH (Personnel)
# -- Deux vues distinctes --
#   * ATELIER : planning postes + conges du personnel fabrication / logistique.
#     Vue historique -- inchangee. Editable par direction / superadmin (+ overrides).
#   * RH      : gestion des conges / soldes de TOUS les employes actifs.
#     Nouvelle vue -- utilisee par comptabilite / direction / superadmin (edition).
ROLES_PLANNING_RH_ATELIER_VIEW = {
    ROLE_DIRECTION,
    ROLE_FABRICATION,
    ROLE_LOGISTIQUE,
    ROLE_EXPEDITION,
    ROLE_SUPERADMIN,
} | ROLES_ADMINISTRATION_ALL
ROLES_PLANNING_RH_ATELIER_EDIT = {ROLE_DIRECTION, ROLE_SUPERADMIN}
ROLES_PLANNING_RH_HR_VIEW = {ROLE_COMPTABILITE, ROLE_DIRECTION, ROLE_SUPERADMIN}
ROLES_PLANNING_RH_HR_EDIT = {ROLE_COMPTABILITE, ROLE_DIRECTION, ROLE_SUPERADMIN}
# Aliases historiques -- union des deux vues pour l'acces a l'application.
ROLES_PLANNING_RH_VIEW  = ROLES_PLANNING_RH_ATELIER_VIEW | ROLES_PLANNING_RH_HR_VIEW
ROLES_PLANNING_RH_EDIT  = ROLES_PLANNING_RH_ATELIER_EDIT | ROLES_PLANNING_RH_HR_EDIT
ROLES_PLANNING_RH_STAFF = {ROLE_FABRICATION, ROLE_LOGISTIQUE}

# Demandes des employés (Planning RH › Demandes) : chaque employé dépose une
# demande, le responsable du planning RH la valide ou la refuse. Une absence
# validée devient un congé (rh_conges) avec son motif. Les motifs d'absence
# eux-mêmes sont un référentiel en base (rh_motifs_absence), pas ici.
RH_DEMANDE_NATURES = (
    ("absence", "Absence"),
    ("horaire", "Aménagement d'horaire"),
    ("echange", "Échange de créneau"),
    ("autre", "Autre demande"),
)
# Un échange passe d'abord par le collègue (attente_collegue), puis par le
# responsable (en_attente). Un refus du collègue clôt la demande (refusee).
RH_DEMANDE_STATUTS = (
    ("attente_collegue", "En attente du collègue"),
    ("en_attente", "En attente"),
    ("validee", "Validée"),
    ("refusee", "Refusée"),
    ("annulee", "Annulée"),
)
# Décompte d'un motif d'absence : sur quel solde il s'impute.
RH_MOTIF_DECOMPTES = (
    ("cp", "Congés payés"),
    ("rtt", "RTT"),
    ("aucun", "Aucun solde"),
)


def rh_demande_natures() -> dict:
    return dict(RH_DEMANDE_NATURES)


def rh_demande_statuts() -> dict:
    return dict(RH_DEMANDE_STATUTS)


def rh_motif_decomptes() -> dict:
    return dict(RH_MOTIF_DECOMPTES)


# Profils utilisateurs exclus du planning RH (comparaison sur nom normalisé : trim + minuscules).
PLANNING_RH_EXCLUDED_NOMS = frozenset({"logistique sifa"})


def default_app_access_for_role(role: str) -> dict:
    """Accès applications issus du seul rôle (avant surcharges utilisateur)."""
    if role == ROLE_SUPERADMIN:
        return {
            "prod": True,
            "planning": True,
            "stock": True,
            "compta": True,
            "myrh": True,
            "expe": True,
            "pricing": True,
            "fabrication": True,
            "settings": True,
            "planning_rh": True,
            "taches": True,
        }
    return {
        "prod": role in ROLES_PROD or role in ROLES_PROD_COMPTA_PLANNING,
        "planning": role in ROLES_PLANNING_VIEW,
        "stock": role in ROLES_STOCK,
        "compta": role in ROLES_COMPTA,
        "myrh": role in ROLES_MYRH,
        "expe": role in ROLES_EXPE,
        "pricing": role in ROLES_PRICING or role in ROLES_PRICING_PRIX_ACHAT,
        "fabrication": role in ROLES_FABRICATION_APP,
        "settings": role in ROLES_SETTINGS,
        # Tout employé ouvre Planning RH pour y déposer ses demandes ; la vue
        # planning et la gestion des congés restent filtrées par rôle dans l'API.
        "planning_rh": True,
        "taches": role in ROLES_TACHES,
    }

# Admin par défaut
DEFAULT_ADMIN_EMAIL = "admin@sifa.fr"
DEFAULT_ADMIN_NOM   = "Administrateur"
DEFAULT_ADMIN_PWD   = "Admin1234!"

# ─── Codes opérations ─────────────────────────────────────────────
CODE_ARRIVEE    = "86"
CODE_DEPART     = "87"
CODE_DEBUT_DOS  = "01"
CODE_FIN_DOS    = "89"
CODE_CALAGE     = "02"
CODE_PRODUCTION = "03"
CODE_REPRISE    = "88"
# 90 = annulation d'un dossier par l'operateur. Cloture la session au meme
# titre que 89 pour le calcul du temps et du metrage : la matiere et le temps
# ont ete reellement consommes, seule la LIVRAISON du dossier n'a pas eu lieu.
CODE_ANNUL_DOS  = "90"

# Ensemble complet des codes traités comme du temps de calage
# (02 calage, 10-12 réglages, 58-60 préparations, 74-75 essais)
#
# Le 67 (vidange four colle) en a été retiré le 26/08/2026 : c'est un
# nettoyage, sa catégorie dans `operations.json` le dit, et MyProd le range
# déjà là (`_CODES_NETTOYAGE` dans app/routers/production.py). Le compter en
# calage gonflait le calage de la modale planning et de la mémoire produit —
# 2h36 sur un dossier relevé — pendant que MyProd affichait le bon chiffre.
CODES_CALAGE: frozenset[str] = frozenset({
    "02", "10", "11", "12", "58", "59", "60", "74", "75"
})

# Calage déclaré à la clôture : au-delà de ce multiple de la médiane de la
# machine, l'écran demande de confirmer les heures recopiées du dossier papier.
CALAGE_ALERTE_FACTEUR = float(os.getenv("CALAGE_ALERTE_FACTEUR", "3"))

# ─── Sanity score (qualité de saisie MyProd) ─────────────────────
# Journée opérateur (86 → 87) plus courte que ce seuil : le départ demande un
# motif, et la journée n'est pénalisée que si le motif n'a pas été donné.
SANITY_JOURNEE_MIN_H = float(os.getenv("SANITY_JOURNEE_MIN_H", "5"))
# Délai laissé après une fin de dossier (89) pour faire l'entrée Z1 avant de
# pénaliser son absence : l'entrée se fait souvent après la clôture.
SANITY_DELAI_Z1_H = float(os.getenv("SANITY_DELAI_Z1_H", "24"))
# Poids minimal d'une journée dans la moyenne pondérée (minutes) : une journée
# réduite à une ou deux saisies ne doit pas disparaître de la moyenne.
SANITY_POIDS_MIN_MIN = float(os.getenv("SANITY_POIDS_MIN_MIN", "60"))
# Métrage d'une bobine frontal/complexe pour estimer le nombre de bobines
# attendues sur un dossier (arrondi supérieur). Les glassines ne comptent pas.
SANITY_METRES_PAR_BOBINE = float(os.getenv("SANITY_METRES_PAR_BOBINE", "12000"))

# ─── Classification opérations ────────────────────────────────────
_ALLOWED_SEVERITY = frozenset({"info", "attention", "critique"})


# ─── Jours fériés nationaux (France métropolitaine) ───────────────
# Source MyCalendrier (calendrier « Jours fériés ») — distinct des jours off planning machine.
FERIES_NATIONAUX_FR: dict[int, list[tuple[str, str]]] = {
    2025: [
        ("2025-01-01", "Jour de l'an"),
        ("2025-04-21", "Lundi de Pâques"),
        ("2025-05-01", "Fête du Travail"),
        ("2025-05-08", "Victoire des Alliés 1945"),
        ("2025-05-29", "Jeudi de l'Ascension"),
        ("2025-06-09", "Lundi de Pentecôte"),
        ("2025-07-14", "Fête Nationale"),
        ("2025-08-15", "Assomption"),
        ("2025-11-01", "La Toussaint"),
        ("2025-11-11", "Armistice 1918"),
        ("2025-12-25", "Noël"),
    ],
    2026: [
        ("2026-01-01", "Jour de l'an"),
        ("2026-04-06", "Lundi de Pâques"),
        ("2026-05-01", "Fête du Travail"),
        ("2026-05-08", "Victoire des Alliés 1945"),
        ("2026-05-14", "Jeudi de l'Ascension"),
        ("2026-05-25", "Lundi de Pentecôte"),
        ("2026-07-14", "Fête Nationale"),
        ("2026-08-15", "Assomption"),
        ("2026-11-01", "La Toussaint"),
        ("2026-11-11", "Armistice 1918"),
        ("2026-12-25", "Noël"),
    ],
    2027: [
        ("2027-01-01", "Jour de l'an"),
        ("2027-03-29", "Lundi de Pâques"),
        ("2027-05-01", "Fête du Travail"),
        ("2027-05-08", "Victoire des Alliés 1945"),
        ("2027-05-06", "Jeudi de l'Ascension"),
        ("2027-05-17", "Lundi de Pentecôte"),
        ("2027-07-14", "Fête Nationale"),
        ("2027-08-15", "Assomption"),
        ("2027-11-01", "La Toussaint"),
        ("2027-11-11", "Armistice 1918"),
        ("2027-12-25", "Noël"),
    ],
}


def national_holidays_between(date_debut: str, date_fin: str) -> list[tuple[str, str]]:
    """Jours fériés nationaux entre deux dates YYYY-MM-DD (inclus)."""
    from datetime import date as _date

    d0 = _date.fromisoformat(str(date_debut)[:10])
    d1 = _date.fromisoformat(str(date_fin)[:10])
    out: list[tuple[str, str]] = []
    for year in range(d0.year, d1.year + 1):
        for ds, label in FERIES_NATIONAUX_FR.get(year, []):
            d = _date.fromisoformat(ds)
            if d0 <= d <= d1:
                out.append((ds, label))
    return out


def validate_operations_config(data: object) -> None:
    """Lève ValueError si la structure de operations.json est invalide."""
    if not isinstance(data, dict) or len(data) == 0:
        raise ValueError("operations.json doit être un objet JSON non vide.")
    for code, entry in data.items():
        ck = str(code).strip()
        if not ck or not re.match(r"^\d+$", ck):
            raise ValueError(f"operations.json : clé de code invalide « {code} ».")
        if not isinstance(entry, dict):
            raise ValueError(f"operations.json : l'entrée « {ck} » doit être un objet.")
        for k in ("severity", "label", "category"):
            if k not in entry:
                raise ValueError(f"operations.json : « {ck} » manque le champ « {k} ».")
            if not isinstance(entry[k], str):
                raise ValueError(f"operations.json : « {ck} ».{k} doit être une chaîne.")
        if entry["severity"] not in _ALLOWED_SEVERITY:
            raise ValueError(
                f"operations.json : « {ck} ».severity invalide (« {entry['severity']} »)."
            )


def load_operations():
    """Charge le référentiel (SQLite prioritaire, repli operations.json)."""
    try:
        from app.services.operations_config import load_operations_dict

        return load_operations_dict()
    except Exception:
        path = os.path.join(BASE_DIR, "operations.json")
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError as e:
            raise RuntimeError(f"Fichier manquant : {path}") from e
        except json.JSONDecodeError as e:
            raise RuntimeError(f"JSON invalide : {path} — {e}") from e
        try:
            validate_operations_config(data)
        except ValueError as e:
            raise RuntimeError(f"operations.json : {e}") from e
        return data


def refresh_operations_cache():
    """Recharge OPERATION_SEVERITY après modification en base."""
    global OPERATION_SEVERITY
    OPERATION_SEVERITY = load_operations()
    return OPERATION_SEVERITY


OPERATION_SEVERITY = load_operations()

def classify_operation(op_str):
    if not op_str:
        return {"code": "", "label": str(op_str), "severity": "info", "category": "autre"}
    op_clean = str(op_str).strip()
    match = re.match(r'^(\d+)', op_clean)
    if match:
        code = match.group(1)
        info = OPERATION_SEVERITY.get(code, {"severity": "info", "label": op_clean, "category": "autre"})
        return {"code": code, **info}
    return {"code": "", "label": op_clean, "severity": "info", "category": "autre"}


# URL de base (pour construire les liens dans les emails)
BASE_URL = os.getenv("BASE_URL", "http://localhost:8000")
# Domaine public prod (liens portail / emails) — surcharge via PUBLIC_BASE_URL ou BASE_URL
PUBLIC_BASE_URL_DEFAULT = "https://www.mysifa.com"


def public_base_url() -> str:
    """URL absolue pour liens emails et portail (jamais localhost si non configuré)."""
    raw = (
        os.getenv("PUBLIC_BASE_URL")
        or os.getenv("BASE_URL")
        or PUBLIC_BASE_URL_DEFAULT
    ).strip().rstrip("/")
    low = raw.lower()
    if not raw or "localhost" in low or "127.0.0.1" in low:
        return PUBLIC_BASE_URL_DEFAULT.rstrip("/")
    return raw

# ─── Chat (GIPHY) ─────────────────────────────────────────────────
GIPHY_API_KEY = os.getenv("GIPHY_API_KEY", "")

# ─── Messagerie : références cliquables ──────────────────────────
# Un mot écrit « #<référence> » dans un message devient un lien vers l'objet.
# Chaque entrée : motif (expression régulière de la référence, sans le #),
# url ({ref} remplacé par la référence encodée), libelle (infobulle).
# Surchargeable par la variable CHAT_LIENS_REFERENCES (même structure en JSON).
_CHAT_LIENS_REFERENCES_DEFAUT = [
    {
        "motif": r"[A-Za-z0-9][A-Za-z0-9._/-]{2,30}",
        "url": "/prod?page=traceabilite&sous=dossiers&dossier={ref}",
        "libelle": "Dossier",
    },
]


def chat_liens_references():
    """Référentiel des liens de la messagerie, validé (motif compilable)."""
    brut = os.getenv("CHAT_LIENS_REFERENCES", "")
    liste = _CHAT_LIENS_REFERENCES_DEFAUT
    if brut:
        try:
            v = json.loads(brut)
            if isinstance(v, list):
                liste = v
        except ValueError:
            pass
    propres = []
    for e in liste:
        if not isinstance(e, dict):
            continue
        motif, url = str(e.get("motif") or ""), str(e.get("url") or "")
        if not motif or "{ref}" not in url or not url.startswith("/"):
            continue
        try:
            re.compile(motif)
        except re.error:
            continue
        propres.append({"motif": motif, "url": url, "libelle": str(e.get("libelle") or "")})
    return propres

# ─── MyExpé — parsing grilles tarifaires (IA) ───────────────────────
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")

# ─── Usage IA — tarifs Anthropic pour le calcul du coût ────────────
# Prix publics en dollars par million de tokens (entrée, sortie), repérés par
# préfixe de l'identifiant de modèle : « claude-sonnet-4-5-20250929 » se range
# sous « claude-sonnet-4-5 ». Le préfixe le plus long l'emporte. La lecture de
# cache coûte 10 % du prix d'entrée, l'écriture 125 %. Le coût est figé à
# l'enregistrement de l'appel : une baisse de tarif ne réécrit pas l'historique.
# Surcharge sans redéploiement : IA_TARIFS_MODELES_JSON='{"claude-x": [1, 5]}'.
_IA_TARIFS_DEFAUT = {
    "claude-haiku-4-5":  (1.00, 5.00),
    "claude-haiku-5-5":  (0.10, 0.50),
    "claude-sonnet-4":   (3.00, 15.00),
    "claude-sonnet-5":   (2.00, 10.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-4-5":   (5.00, 25.00),
    "claude-opus-4-6":   (5.00, 25.00),
    "claude-opus-4-7":   (5.00, 25.00),
    "claude-opus-4-8":   (5.00, 25.00),
    "claude-opus-5":     (5.00, 25.00),
    "claude-opus-5-5":   (4.00, 20.00),
    "claude-fable-5":    (10.00, 50.00),
}
IA_CACHE_LECTURE_FACTEUR = 0.10
IA_CACHE_ECRITURE_FACTEUR = 1.25


def ia_tarifs_modeles() -> dict:
    """Grille {préfixe de modèle: (entrée, sortie)} en $ par million de tokens."""
    tarifs = dict(_IA_TARIFS_DEFAUT)
    brut = os.getenv("IA_TARIFS_MODELES_JSON", "").strip()
    if brut:
        try:
            for cle, val in json.loads(brut).items():
                tarifs[str(cle)] = (float(val[0]), float(val[1]))
        except Exception:
            pass
    return tarifs

# ─── Rentabilité — lecture des devis (parser puis IA) ──────────────
# Chaque commercial devise à sa façon. Le parser à motifs traite le modèle
# maison ; l'IA prend le relais dès qu'un champ clé manque, ou que le fichier
# n'est pas un classeur (PDF, scan, photo d'un tirage).
DEVIS_IA_ACTIVE = os.getenv("DEVIS_IA_ACTIVE", "1") not in ("0", "false", "False")
# claude-sonnet-4-5-20250929 retiré par Anthropic le 30/11/2026 (404 relevé le
# 11/12/2026 sur la lecture des scans d'OF) : devis, FSC, mémo expé et e-mails
# commandes, qui en héritent, échouaient tous sans .env qui le surcharge.
DEVIS_IA_MODELE = os.getenv("DEVIS_IA_MODELE", "claude-sonnet-5-5")
# ─── MyExpé — mémo du matin ────────────────────────────────────────
# Boîte qui expédie le mémo quotidien au service expédition (heure et
# destinataires se règlent dans MyExpé › Pilotage, pas ici).
EXPE_MEMO_FROM = os.getenv("EXPE_MEMO_FROM", EXPE_DEVIS_FROM)
# Modèle qui rédige les points d'attention. Les chiffres du mémo, eux, sont
# calculés par le code : le modèle ne fait que hiérarchiser.
EXPE_MEMO_MODELE = os.getenv("EXPE_MEMO_MODELE", DEVIS_IA_MODELE)

# ─── MyExpé — agent emails de commandes ────────────────────────────
# Boîte relevée en lecture seule par Microsoft Graph (permission Mail.Read
# de l'application Azure sur cette boîte). Activation et délai de relance
# se règlent dans MyExpé › Emails commandes.
EMAILS_COMMANDES_BOITE = os.getenv("EMAILS_COMMANDES_BOITE", "commandes@sifa.pro")
EMAILS_COMMANDES_MODELE = os.getenv("EMAILS_COMMANDES_MODELE", DEVIS_IA_MODELE)

# 16000 et non 4000 : la réflexion des modèles 5.5, toujours active, compte dans max_tokens.
DEVIS_IA_MAX_TOKENS = int(os.getenv("DEVIS_IA_MAX_TOKENS", "16000"))
# Budget de caractères envoyés au modèle. Un classeur de devis embarque ses
# référentiels (feuille « Matière » : 1 488 lignes) : sans plafond, les vingt
# cellules qui portent le devis s'y noient et l'appel coûte pour rien.
DEVIS_IA_MAX_CARACTERES = int(os.getenv("DEVIS_IA_MAX_CARACTERES", "60000"))
# Feuilles lues en priorité, sans plafond serré : celles qui portent le devis.
DEVIS_FEUILLES_PRIORITAIRES = (
    "calcul", "prix", "devis", "demande", "synth", "recap", "récap",
    "offre", "tarif", "chiffrage", "cotation",
)
DEVIS_EXTENSIONS_EXCEL = ("xlsx", "xlsm", "xls")
DEVIS_EXTENSIONS_IMAGE = ("png", "jpg", "jpeg", "webp", "gif")
DEVIS_EXTENSIONS_ACCEPTEES = DEVIS_EXTENSIONS_EXCEL + ("pdf",) + DEVIS_EXTENSIONS_IMAGE
DEVIS_MAX_FILE_MB = int(os.getenv("DEVIS_MAX_FILE_MB", "25"))
# Écart toléré entre « vitesse × temps » et le métrage devisé avant de lever
# une alerte de cohérence sur l'écran de validation.
DEVIS_TOLERANCE_COHERENCE = float(os.getenv("DEVIS_TOLERANCE_COHERENCE", "0.05"))
# Devis d'origine conservés pour l'audit : on doit pouvoir rouvrir le fichier
# qui a produit un chiffre, des mois après.
DEVIS_UPLOAD_DIR = os.path.join(UPLOADS_ROOT, "devis")

# ─── Rentabilité — devisé contre réel ─────────────────────────────
# Valeurs PAR DÉFAUT : la migration `rentabilite_parametres` les pose dans
# `rent_parametres`, d'où elles se modifient dans l'écran (arbitrage d'Eugène
# du 20/11/2026 : 325 €/h par défaut, ajustable). Le code lit la table via
# `app/services/rentabilite_parametres.py`, jamais ces constantes en direct.
#
# Un dossier est réussi quand sa marge brute ET son coût horaire (marge brute
# par heure machine, cellule « Cout Horaire » du classeur) passent les deux
# seuils sur TOUTE leur fourchette.
RENT_SEUIL_MB_PCT = float(os.getenv("RENT_SEUIL_MB_PCT", "40"))
RENT_SEUIL_COUT_HORAIRE = float(os.getenv("RENT_SEUIL_COUT_HORAIRE", "325"))
# Fourchettes des valeurs réelles, selon la précision de leur source. Arbitrées
# le 20/11/2026 : métrage et matière au total compteur ou au déstockage, donc
# fiables à 1 % ; la durée totale à 3 % ; l'erreur de temps se concentre au
# passage calage → production, d'où une fourchette dédiée en minutes.
RENT_FOURCHETTE_DUREE_PCT = float(os.getenv("RENT_FOURCHETTE_DUREE_PCT", "3"))
RENT_FOURCHETTE_FRONTIERE_MN = float(os.getenv("RENT_FOURCHETTE_FRONTIERE_MN", "20"))
RENT_FOURCHETTE_METRAGE_PCT = float(os.getenv("RENT_FOURCHETTE_METRAGE_PCT", "1"))
RENT_FOURCHETTE_MATIERE_PCT = float(os.getenv("RENT_FOURCHETTE_MATIERE_PCT", "1"))
# Au-delà de cet écart entre la surface du compteur et celle de MyStock, ce
# n'est plus de l'imprécision mais une erreur de saisie.
RENT_ECART_CROISEMENT_PCT = float(os.getenv("RENT_ECART_CROISEMENT_PCT", "2"))
# Écart toléré entre un poste lu dans un devis et le même poste recalculé par
# le moteur. Au-delà, le devis est signalé : libellé mal lu ou formule modifiée.
RENT_TOLERANCE_CONTROLE_PCT = float(os.getenv("RENT_TOLERANCE_CONTROLE_PCT", "1"))

# Contrôle produit dans la colonne de la saisie prod (10/12/2026) : sans
# contrôle validé depuis ce délai, machine en production, une fenêtre de
# relance s'ouvre ; fermée, elle revient après CONTROLE_RELANCE_REPETER_MINUTES.
CONTROLE_RELANCE_MINUTES = int(os.getenv("CONTROLE_RELANCE_MINUTES", "90"))
CONTROLE_RELANCE_REPETER_MINUTES = int(os.getenv("CONTROLE_RELANCE_REPETER_MINUTES", "15"))
# Badge du dernier test, en tête de la colonne : vert en dessous de
# CONTROLE_BADGE_VERT_MINUTES, rouge au-delà de CONTROLE_BADGE_ROUGE_MINUTES,
# orange entre les deux (10/12/2026).
CONTROLE_BADGE_VERT_MINUTES = int(os.getenv("CONTROLE_BADGE_VERT_MINUTES", "30"))
CONTROLE_BADGE_ROUGE_MINUTES = int(os.getenv("CONTROLE_BADGE_ROUGE_MINUTES", "45"))
# Résultat hors de ces bornes = rattachement à vérifier (facture d'une autre
# commande, matière d'un autre dossier), pas une rentabilité : le dossier sort
# des compteurs et le dit, au lieu d'écraser le nuage du tableau de bord.
RENT_PLAUSIBLE_MB_MIN = float(os.getenv("RENT_PLAUSIBLE_MB_MIN", "-30"))
RENT_PLAUSIBLE_MB_MAX = float(os.getenv("RENT_PLAUSIBLE_MB_MAX", "90"))
RENT_PLAUSIBLE_COUT_HORAIRE_MAX = float(os.getenv("RENT_PLAUSIBLE_COUT_HORAIRE_MAX", "5000"))
# Écart entre prix facturé et prix du devis au-delà duquel le rattachement est
# à vérifier : un tarif se renégocie de quelques pour cent, pas du double.
RENT_ECART_PRIX_DEVIS_PCT = float(os.getenv("RENT_ECART_PRIX_DEVIS_PCT", "10"))
# Production au-delà de la quantité vendue sans que l'OF l'ait prévue : au-dessus
# de ce pourcentage, ce n'est plus de la tolérance d'impression.
RENT_EXCEDENT_INEXPLIQUE_PCT = float(os.getenv("RENT_EXCEDENT_INEXPLIQUE_PCT", "25"))
# Sans devis, rien ne relie le compteur aux étiquettes : au-delà de ce facteur
# entre la quantité saisie et celle de l'OF, le dossier est « à vérifier ».
RENT_ECART_QTE_OF = float(os.getenv("RENT_ECART_QTE_OF", "3"))

# ─── MyPrint — étiquettes spécifiques ─────────────────────────────
# Tous les rôles qui ont la tuile MyPrint créent, modifient et impriment
# (arbitrage d'Eugène du 14/10/2026). La file des demandes de nouveau format
# reste au super admin.
ROLES_MYPRINT = (
    {ROLE_SUPERADMIN, ROLE_DIRECTION, ROLE_FABRICATION, ROLE_LOGISTIQUE, ROLE_EXPEDITION}
    | ROLES_ADMINISTRATION_ALL
)
# Assistant de paramétrage : lit des photos et PDF d'étiquettes, raisonne sur
# des coordonnées. Sonnet par défaut : suffisant aux essais d'Eugène (14/10/2026),
# Opus et Fable retirés de la liste.
ETIQ_IA_MODELE = os.getenv("ETIQ_IA_MODELE", "claude-sonnet-5-5")
# Modèles proposés dans l'assistant (choix de l'utilisateur à chaque appel).
# (identifiant, libellé, aide, repli serveur). Le repli serveur (« fallbacks »)
# relance la demande sur un autre modèle si celui-ci la refuse ; Haiku ne le
# propose pas. Le serveur refuse tout identifiant absent de cette liste.
ETIQ_IA_MODELES = (
    ("claude-sonnet-5-5", "Claude Sonnet 5.5", "Recommandé — mises en page complètes, lecture des photos et PDF.", True),
    ("claude-haiku-5-5", "Claude Haiku 5.5", "Plus rapide et moins cher, pour les retouches simples.", False),
)


# ─── MyTools — carton optimal (Calculs bobine) ───────────────────
# Catégorie MyStock des cartons, et mots qui écartent une référence de la
# recherche (pièces sans volume utile : couvercle seul, intercalaire).
CARTONS_CATEGORIE = os.getenv("CARTONS_CATEGORIE", "carton")
CARTONS_EXCLUS = tuple(m.strip().lower() for m in os.getenv("CARTONS_EXCLUS", "couvercle,intercalaire").split(",") if m.strip())

# Couches d'une matière enduite, de haut en bas : (catégorie MyStock, libellé).
# Calculs bobine › Métrage additionne leurs épaisseurs (GET /api/tools/couches).
COUCHES_MATIERE = (("frontal", "Frontal"), ("adhesif", "Adhésif"), ("glassine", "Glassine"))

# Familles du référentiel « épaisseurs matière » (mp_metrage_epaisseurs) :
# Métrage bobine lit les épaisseurs, Poids de colle les grammages.
# `anilox` : dépôt d'encre (g/m²) d'un aplat à 100 %.
MATIERE_FAMILLES = (("frontal", "Frontal"), ("glassine", "Glassine"),
                    ("complexe", "Matière enduite"), ("anilox", "Anilox (encre)"))

# Pesées par front (alertes_pesees.py) : une mesure est signalée « à vérifier »
# quand elle s'écarte de la médiane de son dossier (au moins 4 mesures) ou,
# pour une pesée par front, de la médiane des autres fronts de la même
# validation (au moins 3 fronts). Écarts relatifs : 0.3 = 30 %.
PESEES_ECART_DOSSIER = float(os.getenv("PESEES_ECART_DOSSIER", "0.3"))
PESEES_ECART_FRONTS = float(os.getenv("PESEES_ECART_FRONTS", "0.15"))

# Formulaire qu'un code opération ouvre au poste avant que la saisie ne parte
# (operation_codes.formulaire, Paramètres › Opérations). « maintenance » :
# intervention, machine, date, commentaire, enregistrés dans MyMaintenance
# (static/mysifa_maint_saisie.js).
# « changement_laize » : compteur relevé et laize montée par matière en bobine ;
# le déstockage de clôture répartit la matière entre ses laizes
# (app/services/changement_laize.py, static/mysifa_changement_laize.js).
OPERATION_FORMULAIRES = (
    ("maintenance", "Opération de maintenance (MyMaintenance)"),
    ("changement_laize", "Changement de laize (compteur et laize montée)"),
)

# ─── MyTools — convertisseur (repris de Prismix) ──────────────────
# Taille totale d'un envoi, conversions serveur simultanées (LibreOffice et
# ffmpeg sont gourmands), quota par utilisateur et par heure.
CONVERTIR_MAX_MO = int(os.getenv("CONVERTIR_MAX_MO", "300"))
CONVERTIR_PARALLELE = int(os.getenv("CONVERTIR_PARALLELE", "2"))
CONVERTIR_PAR_HEURE = int(os.getenv("CONVERTIR_PAR_HEURE", "60"))

# ─── MyTools — Éditeur PDF, fonctions IA ─────────────────────────
# Résumer, poser une question, extraire des données, détecter les champs d'un
# PDF à plat. Le PDF produit dans le navigateur est envoyé tel quel à Claude
# (seules ces fonctions font sortir un document du poste). Taille d'envoi
# bornée : l'API refuse au-delà de 32 Mo (base64 compris).
PDF_IA_MODELE = os.getenv("PDF_IA_MODELE", "claude-sonnet-5-5")

# MyExpé — lecture d'une grille tarifaire transporteur par Claude, en dernier
# recours quand aucun lecteur de tableau n'a reconnu le fichier
# (app/services/expe_tarif_lecture.py). La grille revient en tableau compact :
# une grille de 2 000 cases tient en quelques milliers de tokens.
TARIF_TRANSPORT_IA_MODELE = os.getenv("TARIF_TRANSPORT_IA_MODELE", "claude-opus-5-5")
PDF_IA_MAX_MO = int(os.getenv("PDF_IA_MAX_MO", "20"))
PDF_IA_PAR_HEURE = int(os.getenv("PDF_IA_PAR_HEURE", "40"))

# ─── Réunions — mode écoute ──────────────────────────────────────
# L'audio d'une réunion enregistrée reste sur le serveur : il est transcrit
# ici (faster-whisper, tools/requirements-transcription.txt), puis supprimé. Seul le
# TEXTE de la transcription part chez Claude pour proposer le brief, comme les
# documents de l'Éditeur PDF. Spec : docs/reunions-mode-ecoute.md.
#
# Modèle : bench du 2026-11-05 sur le VPS (2 cœurs, 1 thread) — large-v3-turbo
# transcrit 1 h de réunion en ~1 h sans ralentir l'application.
ECOUTE_DIR = os.getenv("ECOUTE_DIR", os.path.join(DATA_DIR, "ecoute"))
TRANSCRIPTION_MODELE = os.getenv("TRANSCRIPTION_MODELE", "large-v3-turbo")
TRANSCRIPTION_THREADS = int(os.getenv("TRANSCRIPTION_THREADS", "1"))
# Un seul job de transcription à la fois sur la machine : prod et v1 partagent
# le même CPU, donc le même verrou (fichier hors des dossiers des instances).
TRANSCRIPTION_VERROU = os.getenv("TRANSCRIPTION_VERROU", "/tmp/mysifa-transcription.lock")
ECOUTE_MORCEAU_MAX_MO = int(os.getenv("ECOUTE_MORCEAU_MAX_MO", "8"))
ECOUTE_DUREE_MAX_H = int(os.getenv("ECOUTE_DUREE_MAX_H", "4"))
# Une écoute sans nouveau morceau depuis ce délai est réputée arrêtée (onglet
# fermé, téléphone éteint) : ce qui est arrivé part en transcription.
ECOUTE_SILENCE_MIN = int(os.getenv("ECOUTE_SILENCE_MIN", "20"))
# Transcription brute conservée N jours après validation, puis purgée : seul le
# brief validé reste.
ECOUTE_RETENTION_JOURS = int(os.getenv("ECOUTE_RETENTION_JOURS", "30"))
REUNION_IA_MODELE = os.getenv("REUNION_IA_MODELE", PDF_IA_MODELE)
# Preflight BAT de l'éditeur PDF : seuils d'alerte. Résolution minimale d'une
# image à sa taille d'impression, épaisseur de trait minimale (un filet plus fin
# disparaît à l'impression flexo), fond perdu attendu autour du format fini.
PREFLIGHT_DPI_MIN = int(os.getenv("PREFLIGHT_DPI_MIN", "300"))
PREFLIGHT_TRAIT_MIN_PT = float(os.getenv("PREFLIGHT_TRAIT_MIN_PT", "0.25"))
PREFLIGHT_FOND_PERDU_MM = float(os.getenv("PREFLIGHT_FOND_PERDU_MM", "3"))
# Actions enregistrées (suites d'étapes rejouées par lot) : nombre par
# utilisateur et taille du JSON d'une action.
PDF_ACTIONS_MAX = int(os.getenv("PDF_ACTIONS_MAX", "50"))
PDF_ACTIONS_MAX_OCTETS = 20000


def etiq_ia_modeles() -> list[dict]:
    return [{"id": i, "libelle": l, "aide": a, "repli": r} for i, l, a, r in ETIQ_IA_MODELES]


# Création d'une étiquette depuis une photo (MyPrint, accès direct) : formats
# de rouleau courants, proposés à l'assistant quand l'utilisateur ne donne pas
# le format (largeur × hauteur en mm). L'API Anthropic refuse une image de
# plus de 5 Mo : le navigateur réduit la photo avant l'envoi, le serveur
# refuse le reste avec un message clair.
ETIQ_FORMATS_STANDARD = (
    (100, 150), (100, 100), (100, 50), (105, 50), (120, 105), (148, 105),
    (148, 210), (60, 40), (50, 25), (70, 50), (80, 60),
)
ETIQ_PHOTO_IMAGE_MAX_OCTETS = int(os.getenv("ETIQ_PHOTO_IMAGE_MAX_OCTETS", str(5 * 1024 * 1024)))
ETIQ_PHOTO_MAX_FICHIERS = 4

# Étiquettes spécifiques — niveau BarTender (22/10/2026).
# Préfixe entreprise GS1 propre (7 à 10 chiffres). Vide par défaut : SIFA n'en
# a pas, les SSCC sont ceux des clients (fournis, ou calculés sur la plage
# qu'un client confie avec son préfixe, réglée dans l'étiquette).
ETIQ_GS1_PREFIXE = re.sub(r"\D", "", os.getenv("ETIQ_GS1_PREFIXE", ""))[:10]
# Usages de la bibliothèque (catégorie d'une étiquette, en plus du client).
ETIQ_USAGES = (
    ("bobine", "Bobine"), ("palette", "Palette"), ("carton", "Carton"),
    ("echantillon", "Échantillon"), ("expedition", "Expédition"),
)
# Qui peut modifier un objet verrouillé (logo, mentions) ou un calque figé.
# Les autres rôles MyPrint gardent l'édition du reste (arbitrage du 14/10/2026).
ETIQ_ROLES_CONCEPTION = {ROLE_SUPERADMIN, ROLE_DIRECTION} | ROLES_ADMINISTRATION_ALL


def etiq_usages() -> list[dict]:
    return [{"id": i, "libelle": l} for i, l in ETIQ_USAGES]


# MyQualité › Formulaires : l'assistant construit un formulaire depuis une
# consigne ou un formulaire papier (photo, PDF). Même liste et même logique
# que les étiquettes spécifiques : choix de l'utilisateur à chaque appel,
# identifiant hors liste refusé par le serveur.
FORMULAIRES_IA_MODELE = os.getenv("FORMULAIRES_IA_MODELE", "claude-sonnet-5-5")
FORMULAIRES_IA_MODELES = (
    ("claude-sonnet-5-5", "Claude Sonnet 5.5", "Recommandé — formulaires complets, lecture des documents scannés.", True),
    ("claude-haiku-5-5", "Claude Haiku 5.5", "Plus rapide et moins cher, pour les retouches simples.", False),
)


def formulaires_ia_modeles() -> list[dict]:
    return [{"id": i, "libelle": l, "aide": a, "repli": r} for i, l, a, r in FORMULAIRES_IA_MODELES]


# Maintenance › alertes : l'assistant crée ou modifie une alerte (déclencheur,
# machines, questionnaire) depuis une consigne ou une fiche de contrôle papier.
# Mêmes modèles que les formulaires de MyQualité.
ALERTES_IA_MODELE = os.getenv("ALERTES_IA_MODELE", FORMULAIRES_IA_MODELE)


def alertes_ia_modeles() -> list[dict]:
    return formulaires_ia_modeles()


# ─── Aide machine (Saisie Production, onglet « Aide machine ») ─────
# Diagnostic assisté par l'IA à partir de la documentation machine, et fiches
# de formation (routines, réglages, dépannage). Réservé au superadmin le temps
# de la mise au point : élargir ce jeu de rôles suffit à l'ouvrir aux
# conducteurs, la page et l'API le lisent toutes les deux.
ROLES_AIDE_MACHINE = {ROLE_SUPERADMIN}
# Qui ajoute, modifie ou retire des fiches et des documents.
ROLES_AIDE_MACHINE_EDITION = {ROLE_SUPERADMIN}
AIDE_MACHINE_IA_MODELE = os.getenv("AIDE_MACHINE_IA_MODELE", "claude-sonnet-5-5")
# Dossier racine de la GED (explorateur de documents) qui reçoit les notices
# et documents machine, un sous-dossier par machine.
AIDE_MACHINE_GED_DOSSIER = os.getenv("AIDE_MACHINE_GED_DOSSIER", "Documentation machines")

# Données machine en direct (OPC UA, docs/donnees-machine-opcua.md). Qui voit
# la vue en direct dans /fabrication et MyProd › Production, et qui qualifie
# les sources et variables dans Paramètres › Machines › Données automate.
# Superadmin pendant la semaine d'essai : élargir le jeu suffit à ouvrir.
ROLES_MACHINE_DIRECT = {ROLE_SUPERADMIN}
ROLES_MACHINE_SIGNAUX_EDITION = {ROLE_SUPERADMIN}
# Sans nouvelle du collecteur depuis ce délai, la vue dit « collecteur muet »
# (le collecteur envoie au moins toutes les 20 s, même machine arrêtée).
MACHINE_DIRECT_MUET_S = int(os.getenv("MACHINE_DIRECT_MUET_S", "60"))
# Arrêts détectés sur la vitesse automate (étape 5). Le seuil de vitesse et la
# durée qui sépare un arrêt d'un micro-arrêt se règlent par source dans
# Paramètres (machine_sources). Ici : la fenêtre gardée avant chaque arrêt, et
# la marge de rapprochement avec la saisie opérateur (un arrêt saisi quelques
# minutes après sa fin reste rapproché).
MACHINE_AVANT_ARRET_S = int(os.getenv("MACHINE_AVANT_ARRET_S", "60"))
MACHINE_RAPPROCHEMENT_MARGE_MIN = int(os.getenv("MACHINE_RAPPROCHEMENT_MARGE_MIN", "5"))
# Collecteur 1.3 : un marqueur « je lis l'automate » toutes les 30 s. Plus de
# MACHINE_TROU_S sans rien de lui : période sans données, l'arrêt en cours
# s'arrête à la dernière lecture au lieu de s'allonger à l'aveugle.
MACHINE_TROU_S = int(os.getenv("MACHINE_TROU_S", "120"))
# Journal automatique de marche (vue En direct) : après « Démarrer un
# dossier » ou une opération de calage, tout ce qui précède la première marche
# stable est du calage. Catégories du référentiel des opérations proposées
# pour qualifier un arrêt :
MACHINE_CODE_DEBUT_DOSSIER = os.getenv("MACHINE_CODE_DEBUT_DOSSIER", "01")
# Bornes d'un passage de dossier dans la saisie : il court de « Démarrer un
# dossier » à « Fin de production » (fin_dossier = 1 : dossier clôturé, sinon
# reprise plus tard) ; un départ du personnel l'interrompt aussi.
MACHINE_CODE_FIN_PRODUCTION = os.getenv("MACHINE_CODE_FIN_PRODUCTION", "89")
MACHINE_CODE_ARRIVEE = os.getenv("MACHINE_CODE_ARRIVEE", "86")
MACHINE_CODE_DEPART = os.getenv("MACHINE_CODE_DEPART", "87")
# Arrêt écrit seul dans la saisie quand la machine le détecte (au-delà du
# seuil de saisie de la source) : le conducteur en donne la cause après coup.
# Tant que ce code reste, l'arrêt est « à saisir » dans le journal et le TRS.
MACHINE_CODE_ARRET_A_PRECISER = os.getenv("MACHINE_CODE_ARRET_A_PRECISER", "49")
MACHINE_CATEGORIES_CALAGE = ("calage",)
MACHINE_CATEGORIES_ARRET = ("arret", "appro", "nettoyage", "technique", "pause")
# Catégories d'opération qui disent « la machine tourne » : elles ne justifient
# pas un arrêt. Toute autre catégorie saisie pendant l'arrêt le justifie.
MACHINE_CATEGORIES_MARCHE = ("production",)
# Journal de marche : catégories qui ne disent rien de la machine (arrivée,
# départ, démarrer un dossier, fin de production) — jamais la cause d'un arrêt.
MACHINE_CATEGORIES_PERSONNEL = ("personnel",)
# Arrêt expliqué par le conducteur (casse, nettoyage…) : il dure jusqu'à sa
# saisie de production, essais de marche compris. Une marche d'au moins ce
# temps avant cette saisie y met fin quand même (reprise saisie en retard).
MACHINE_MARCHE_OUBLI_S = int(os.getenv("MACHINE_MARCHE_OUBLI_S", "600"))
# Fin de calage proposée à la clôture : début de la première marche sans
# interruption de cette durée, compteur qui avance. Plus long que la marche
# stable du journal : un essai de 3 min pendant le calage ne doit pas la
# déclencher.
MACHINE_FIN_CALAGE_STABLE_S = int(os.getenv("MACHINE_FIN_CALAGE_STABLE_S", "600"))
AIDE_MACHINE_GED_TOUTES = os.getenv("AIDE_MACHINE_GED_TOUTES", "Toutes machines")
# Texte de documentation envoyé à l'IA par question (caractères). Au-delà, les
# documents les plus proches de la question passent en premier.
AIDE_MACHINE_CORPUS_MAX_CAR = int(os.getenv("AIDE_MACHINE_CORPUS_MAX_CAR", "350000"))
AIDE_MACHINE_DOC_MAX_CAR = int(os.getenv("AIDE_MACHINE_DOC_MAX_CAR", "120000"))
# Thèmes des fiches : petit référentiel figé, lu via aide_machine_themes().
AIDE_MACHINE_THEMES = (
    ("securite", "Règles et sécurité"),
    ("routine_matin", "Démarrage du matin"),
    ("preparation", "Préparer un dossier"),
    ("reglage", "Réglages et paramètres"),
    ("controle", "Contrôles et traçabilité"),
    ("depannage", "Dépannage"),
    ("entretien", "Entretien et nettoyage"),
    ("fin_journee", "Fin de journée"),
    ("formation", "Formation"),
)


def aide_machine_themes() -> list[dict]:
    return [{"cle": k, "libelle": l} for k, l in AIDE_MACHINE_THEMES]
ETIQ_UPLOAD_DIR = os.path.join(UPLOADS_ROOT, "etiquettes_specifiques")

# ─── Agent IA (widget présent sur tout le site) ───────────────────
# Arbitrage d'Eugène du 14/10/2026 : l'agent est réservé aux bureaux. Il lit
# comme le connecteur MCP (base MySifa + miroir RVGI, tables RH / paie /
# messagerie exclues) et propose des actions que l'utilisateur confirme.
ROLES_AGENT_IA = (
    {ROLE_SUPERADMIN, ROLE_DIRECTION, ROLE_COMMERCIAL, ROLE_COMPTABILITE, ROLE_EXPEDITION}
    | ROLES_ADMINISTRATION_ALL
)
# Qui lit le miroir RVGI (commandes, factures, tiers) depuis l'agent.
ROLES_AGENT_RVGI = set(ROLES_AGENT_IA)
AGENT_IA_MODELE = os.getenv("AGENT_IA_MODELE", "claude-sonnet-5-5")
# (identifiant, libellé, aide, repli serveur) — même logique que ETIQ_IA_MODELES.
AGENT_IA_MODELES = (
    ("claude-sonnet-5-5", "Sonnet 5.5", "Recommandé — croise plusieurs sources, écrit le SQL.", True),
    ("claude-haiku-5-5", "Haiku 5.5", "Plus rapide, pour les questions simples.", False),
)
AGENT_IA_MAX_TOURS = int(os.getenv("AGENT_IA_MAX_TOURS", "12"))
AGENT_IA_RATE_MAX = int(os.getenv("AGENT_IA_RATE_MAX", "20"))      # requêtes / minute / utilisateur
# Une action proposée et pas confirmée dans ce délai n'est plus exécutable.
AGENT_IA_ACTION_TTL_MIN = int(os.getenv("AGENT_IA_ACTION_TTL_MIN", "30"))
# Conversations gardées par utilisateur (les plus anciennes au-delà sont purgées).
AGENT_IA_CONVERSATIONS_MAX = int(os.getenv("AGENT_IA_CONVERSATIONS_MAX", "50"))
# Bulle d'annonce au-dessus du bouton de l'agent. Changer la clé la refait
# apparaître chez tout le monde ; texte vide = pas de bulle.
AGENT_IA_ANNONCE_CLE = os.getenv("AGENT_IA_ANNONCE_CLE", "agent-2026-10")
AGENT_IA_ANNONCE_TEXTE = os.getenv(
    "AGENT_IA_ANNONCE_TEXTE",
    "Mise à niveau de l'agent IA : il lit toutes les données et prépare vos saisies. Testez-moi.")
AGENT_IA_ANNONCE_ROLES = ROLES_ADMIN


def agent_ia_modeles() -> list[dict]:
    return [{"id": i, "libelle": l, "aide": a, "repli": r} for i, l, a, r in AGENT_IA_MODELES]
ETIQ_PIECE_MAX_OCTETS = int(os.getenv("ETIQ_PIECE_MAX_OCTETS", str(15 * 1024 * 1024)))

# ─── MyTradu

# ─── MyTraduction (DeepL) ─────────────────────────────────────────
# Clé API DeepL — obtenue sur https://www.deepl.com/pro-api
# Le suffixe ":fx" indique la Free API (500k caractères/mois).
# Sans suffixe = Pro API (URL différente, quota selon plan).
DEEPL_API_KEY = os.getenv("DEEPL_API_KEY", "")
# URL API DeepL — Free ou Pro (surchargée par .env si besoin)
DEEPL_API_URL = os.getenv(
    "DEEPL_API_URL",
    "https://api-free.deepl.com/v2" if DEEPL_API_KEY.endswith(":fx") else "https://api.deepl.com/v2",
)


# --- MyQualite > Certifications SIFA > Explorateur de documents (GED) ---
# Taille maximale d'un document depose dans l'explorateur.
# Surcharge possible via la variable d'environnement GED_MAX_FILE_MB.
GED_MAX_FILE_MB = int(os.getenv("GED_MAX_FILE_MB", "20"))

# Liste noire d'extensions : tout est accepte SAUF les executables et les
# scripts. Une liste noire (et non blanche) est le choix retenu pour ne pas
# bloquer un format metier inattendu ; l'extension testee est la derniere du
# nom, donc "facture.pdf.exe" est bien refuse.
GED_BLOCKED_EXTENSIONS = {
    "exe", "msi", "com", "scr", "pif", "cpl", "bat", "cmd", "hta", "msc",
    "vbs", "vbe", "js", "jse", "wsf", "wsh", "ws", "ps1", "psm1", "psc1",
    "sh", "bash", "zsh", "csh", "run", "bin", "app", "apk", "jar",
    "dll", "sys", "drv", "ocx", "scf", "lnk", "reg", "gadget",
    "deb", "rpm", "dmg", "pkg", "iso", "img", "vbscript",
}


# ─── Gestionnaire de tâches (/taches) ─────────────────────────────
# Référentiels FIGÉS et STRUCTURANTS du suivi de tâches interne : ils décrivent
# le workflow de l'outil, pas l'entreprise cliente. Ils vivent donc ici (règle
# Kernse « petit référentiel figé → constante Python lue via une fonction »).
# Aucune valeur SIFA-spécifique — un client Kernse les utilise tels quels.
#
# Le seul référentiel potentiellement variable est TACHES_MODULES : il liste
# les modules produit auxquels une tâche peut être rattachée. Il est surchargeable
# via la variable d'environnement TACHES_MODULES (codes séparés par des virgules,
# format "code:Libellé").

TACHES_MAX_FILE_MB = int(os.getenv("TACHES_MAX_FILE_MB", "25"))

# Pièces jointes des documents de l'Outil RH (MyCompta) : taille maximale d'un
# fichier. Formats acceptés (PDF, JPG, PNG, WEBP, HEIC) : app/routers/rh_outil.py.
RH_OUTIL_MAX_FILE_MB = int(os.getenv("RH_OUTIL_MAX_FILE_MB", "10"))

# Types de contrat d'un employé. Source unique pour la Paie (fiche employé) et
# l'Outil RH, qui écrivent tous deux dans paie_employes.contrat_type.
CONTRATS_TYPES = ("CDI", "CDD", "Intérim", "Stage", "Apprentissage")
# Contrats sans date de fin : la date de fin n'est ni demandée ni affichée.
CONTRATS_DUREE_INDETERMINEE = frozenset({"CDI"})
# Outil RH : la fin d'un contrat est signalée ce nombre de jours avant l'échéance.
RH_OUTIL_ALERTE_FIN_CONTRAT_JOURS = int(os.getenv("RH_OUTIL_ALERTE_FIN_CONTRAT_JOURS", "15"))
# MyRH : motifs proposés à l'archivage d'un employé (départ de l'entreprise).
RH_OUTIL_MOTIFS_SORTIE = (
    "Fin de contrat", "Démission", "Rupture conventionnelle", "Licenciement",
    "Retraite", "Fin de mission", "Autre",
)

# Colonnes du Kanban. `final=True` marque les statuts qui clôturent une tâche
# (horodatage done_at, exclusion des compteurs « ouvert »).
TACHES_STATUTS = (
    {"code": "backlog",  "label": "Boîte à idées", "couleur": "muted",  "final": False},
    {"code": "a_faire",  "label": "À faire",     "couleur": "accent", "final": False},
    {"code": "en_cours", "label": "En cours",    "couleur": "warn",   "final": False},
    {"code": "revue",    "label": "En revue",    "couleur": "accent", "final": False},
    {"code": "termine",  "label": "Terminé",     "couleur": "ok",     "final": True},
)

TACHES_PRIORITES = (
    {"code": "basse",     "label": "Basse",     "couleur": "muted",  "poids": 0},
    {"code": "normale",   "label": "Normale",   "couleur": "accent", "poids": 1},
    {"code": "haute",     "label": "Haute",     "couleur": "warn",   "poids": 2},
    {"code": "critique",  "label": "Critique",  "couleur": "danger", "poids": 3},
)

TACHES_TYPES = (
    {"code": "bug",        "label": "Bug"},
    {"code": "evolution",  "label": "Évolution"},
    {"code": "feature",    "label": "Nouvelle fonctionnalité"},
    {"code": "technique",  "label": "Technique / dette"},
    {"code": "support",    "label": "Support"},
    {"code": "autre",      "label": "Autre"},
)

_TACHES_MODULES_DEFAUT = (
    "portail:Portail",
    "prod:MyProd",
    "planning:Planning machine",
    "stock:MyStock",
    "fabrication:Saisie Prod",
    "expe:MyExpé",
    "compta:MyCompta",
    "qualite:MyQualité",
    "maintenance:Maintenance",
    "ao:MyAO",
    "bat:MyBAT",
    "print:MyTools",
    "planning_rh:Planning RH",
    "pricing:Coûts matières",
    "coffre:Coffres",
    "rh_coffre:Coffre RH",
    "paie:Paie",
    "erp:ERP RVGI",
    "reunions:Réunions",
    "taches:Gestionnaire de tâches",
    "messages:Messagerie",
    "calendrier:Calendrier",
    "settings:Paramètres",
    "infra:Infrastructure / déploiement",
    "autre:Autre",
)


def taches_modules() -> list[dict]:
    """Modules auxquels une tâche peut être rattachée (code + libellé).

    Surcharge : TACHES_MODULES="code:Libellé,code2:Libellé 2" dans .env.
    """
    raw = os.getenv("TACHES_MODULES", "").strip()
    entries = [e.strip() for e in raw.split(",") if e.strip()] if raw else list(_TACHES_MODULES_DEFAUT)
    out: list[dict] = []
    for entry in entries:
        code, _, label = entry.partition(":")
        code = code.strip()
        if not code:
            continue
        out.append({"code": code, "label": (label.strip() or code)})
    return out


def taches_statuts() -> list[dict]:
    return [dict(s) for s in TACHES_STATUTS]


def taches_priorites() -> list[dict]:
    return [dict(p) for p in TACHES_PRIORITES]


def taches_types() -> list[dict]:
    return [dict(t) for t in TACHES_TYPES]


# Services auxquels une tâche peut être rattachée. Un service EST un rôle : la
# question « qui doit voir cette tâche » a la même réponse que « qui travaille
# dessus ». Pas de référentiel parallèle à tenir à jour, et un rôle ajouté demain
# devient automatiquement un service.
TACHES_SERVICES_CODES = ASSIGNABLE_ROLES | {ROLE_SUPERADMIN}


def taches_services() -> list[dict]:
    """Services rattachables à une tâche (code + libellé), triés par libellé."""
    return [{"code": r, "label": role_label(r)}
            for r in sorted(TACHES_SERVICES_CODES, key=lambda x: role_label(x).casefold())]


TACHES_STATUTS_CODES = {s["code"] for s in TACHES_STATUTS}
TACHES_STATUTS_FINAUX = {s["code"] for s in TACHES_STATUTS if s["final"]}
TACHES_PRIORITES_CODES = {p["code"] for p in TACHES_PRIORITES}
TACHES_TYPES_CODES = {t["code"] for t in TACHES_TYPES}


# ─── Catégories fournisseurs ──────────────────────────────────────
# Ce que le fournisseur nous fournit. Référentiel court et structurant :
# une constante lue par une fonction, jamais interpolée en dur dans un
# template (règle CLAUDE.md). Les valeurs ci-dessous sont celles de SIFA ;
# une instance Kernse surcharge via FOURNISSEUR_CATEGORIES (JSON) dans .env.
#
# Cette liste est la SOURCE DE VÉRITÉ unique, côté serveur comme côté client
# (servie par GET /api/fournisseurs/categories). Un code absent d'ici est un
# code fantôme : il ne peut être ni affiché lisiblement, ni décoché.
_FOURNISSEUR_CATEGORIES_DEFAUT = (
    {"code": "mandrin",       "label": "Mandrin"},
    {"code": "palette",       "label": "Palette"},
    {"code": "adhesif",       "label": "Adhésif"},
    {"code": "carton",        "label": "Carton"},
    {"code": "frontal",       "label": "Frontal"},
    {"code": "glassine",      "label": "Glassine"},
    {"code": "complexe",      "label": "Complexe"},
    {"code": "autre",         "label": "Autre"},
    {"code": "negoce",        "label": "Négoce"},
    {"code": "sous_traitant", "label": "Sous-traitant"},
)


def _charger_fournisseur_categories() -> tuple:
    """Lit FOURNISSEUR_CATEGORIES depuis l'env (JSON), sinon défaut SIFA."""
    brut = os.getenv("FOURNISSEUR_CATEGORIES", "").strip()
    if not brut:
        return _FOURNISSEUR_CATEGORIES_DEFAUT
    try:
        import json as _json
        items = _json.loads(brut)
        propres = []
        for it in items:
            code = str(it.get("code", "")).strip()
            if not code:
                continue
            propres.append({"code": code, "label": str(it.get("label") or code).strip()})
        return tuple(propres) or _FOURNISSEUR_CATEGORIES_DEFAUT
    except Exception:
        # Un .env mal formé ne doit pas priver l'app de son référentiel :
        # on retombe sur le défaut plutôt que de démarrer sans catégories.
        return _FOURNISSEUR_CATEGORIES_DEFAUT


FOURNISSEUR_CATEGORIES = _charger_fournisseur_categories()
FOURNISSEUR_CATEGORIES_CODES = {c["code"] for c in FOURNISSEUR_CATEGORIES}


def fournisseur_categories() -> list[dict]:
    return [dict(c) for c in FOURNISSEUR_CATEGORIES]


def fournisseur_categorie_label(code: str) -> str:
    for c in FOURNISSEUR_CATEGORIES:
        if c["code"] == code:
            return c["label"]
    return code


# ─── Postes de déroulement ────────────────────────────────────────
# Une machine d'étiquettes déroule deux bandes : le frontal (ce qui sera
# imprimé) et la glassine (le support siliconé). Un complexe arrive déjà
# contrecollé et se monte à la place du frontal. Ce petit référentiel dit
# quelle catégorie de bobine va sur quel poste ; le NOMBRE de postes et de
# places par machine, lui, est une donnée d'atelier et vit en base
# (`machine_postes_deroulement`, Paramètres › Machines).
_POSTES_DEROULEMENT_DEFAUT = (
    {"code": "frontal",  "label": "Frontal",  "categories": ("frontal", "complexe")},
    {"code": "glassine", "label": "Glassine", "categories": ("glassine",)},
)

# Catégories qu'une bobine peut porter au scan, dans l'ordre des boutons.
CATEGORIES_BOBINE = ("frontal", "complexe", "glassine")

# Salle d'encre : poids d'un pot d'encre plein (kg). Tous les pots de la salle
# ont le même : l'inventaire ne compte que des pots, le poids s'en déduit.
ENCRE_KG_PAR_POT = float(os.getenv("ENCRE_KG_PAR_POT", "5"))
# Fréquence d'inventaire d'une salle d'encre tant qu'aucune n'a été réglée
# depuis l'écran de la salle (jours).
ENCRE_INVENTAIRE_FREQUENCE_JOURS = int(os.getenv("ENCRE_INVENTAIRE_FREQUENCE_JOURS", "30"))
# Destinataires du PDF envoyé à la clôture d'un inventaire d'encres (virgules).
ENCRE_INVENTAIRE_DESTINATAIRES = [
    a.strip() for a in os.getenv(
        "ENCRE_INVENTAIRE_DESTINATAIRES",
        "laboratoire@sifa.pro,eleconte@sifa.pro,fmehdi@sifa.pro",
    ).split(",") if a.strip()
]


def postes_deroulement() -> list[dict]:
    return [dict(p, categories=list(p["categories"])) for p in _POSTES_DEROULEMENT_DEFAUT]


def poste_pour_categorie(categorie: str | None) -> str | None:
    """Le poste où se monte une bobine de cette catégorie, ou None."""
    c = (categorie or "").strip().lower()
    for p in _POSTES_DEROULEMENT_DEFAUT:
        if c in p["categories"]:
            return p["code"]
    return None


# ─── Conditions d'achat fournisseur ───────────────────────────────
# Trois petits référentiels structurants : ils qualifient la relation d'achat,
# pas l'entreprise. Constantes lues par des fonctions (jamais interpolées en
# dur dans un template), surchargeables par variable d'environnement JSON pour
# une instance Kernse. Aucun nom propre ici : « par transporteur affrété » est
# un mode de livraison, le nom du transporteur est une donnée qui vit en base.

_MODES_REGLEMENT_DEFAUT = (
    {"code": "virement",              "label": "Virement"},
    {"code": "virement_proforma",     "label": "Virement sur proforma"},
    {"code": "virement_pre_expedition", "label": "Virement avant expédition"},
    {"code": "comptant",              "label": "Comptant"},
    {"code": "carte",                 "label": "Carte bancaire"},
    {"code": "cheque",                "label": "Chèque"},
    {"code": "prelevement",           "label": "Prélèvement"},
    {"code": "lcr_acceptee",          "label": "LCR acceptée"},
    {"code": "lcr_non_acceptee",      "label": "LCR non acceptée"},
    {"code": "bor",                   "label": "BOR"},
    {"code": "autre",                 "label": "Autre"},
)

_MODES_LIVRAISON_DEFAUT = (
    {"code": "par_nos_soins",  "label": "Par nos soins"},
    {"code": "par_vos_soins",  "label": "Par ses soins"},
    {"code": "transporteur",   "label": "Par transporteur affrété"},
    {"code": "enlevement",     "label": "Enlèvement sur place"},
)

# Position fiscale : elle décide du traitement de la TVA sur la facture d'achat.
# Une valeur fausse ici se traduit par une écriture comptable fausse, d'où le
# refus d'un code hors référentiel côté API.
_REGIMES_TVA_DEFAUT = (
    {"code": "soumis_tva", "label": "Soumis à TVA"},
    {"code": "exonere",    "label": "Exonéré"},
    {"code": "cee",        "label": "CEE (autoliquidation)"},
    {"code": "export",     "label": "Export (hors UE)"},
)


def _charger_referentiel_achat(env_var: str, defaut: tuple) -> tuple:
    """Lit un référentiel {code,label} depuis l'env (JSON), sinon le défaut.

    Même repli silencieux que les catégories : un .env mal formé ne doit pas
    priver l'application d'un référentiel dont dépend l'affichage d'une fiche.
    """
    brut = os.getenv(env_var, "").strip()
    if not brut:
        return defaut
    try:
        import json as _json
        items = _json.loads(brut)
        propres = []
        for it in items:
            code = str(it.get("code", "")).strip()
            if not code:
                continue
            propres.append({"code": code, "label": str(it.get("label") or code).strip()})
        return tuple(propres) or defaut
    except Exception:
        return defaut


MODES_REGLEMENT = _charger_referentiel_achat("MODES_REGLEMENT", _MODES_REGLEMENT_DEFAUT)
MODES_LIVRAISON = _charger_referentiel_achat("MODES_LIVRAISON", _MODES_LIVRAISON_DEFAUT)
REGIMES_TVA = _charger_referentiel_achat("REGIMES_TVA", _REGIMES_TVA_DEFAUT)

MODES_REGLEMENT_CODES = {c["code"] for c in MODES_REGLEMENT}
MODES_LIVRAISON_CODES = {c["code"] for c in MODES_LIVRAISON}
REGIMES_TVA_CODES = {c["code"] for c in REGIMES_TVA}


def modes_reglement() -> list[dict]:
    return [dict(c) for c in MODES_REGLEMENT]


def modes_livraison() -> list[dict]:
    return [dict(c) for c in MODES_LIVRAISON]


def regimes_tva() -> list[dict]:
    return [dict(c) for c in REGIMES_TVA]


def _label_referentiel(items: tuple, code: str) -> str:
    for c in items:
        if c["code"] == code:
            return c["label"]
    return code or ""


def mode_reglement_label(code: str) -> str:
    return _label_referentiel(MODES_REGLEMENT, code)


def mode_livraison_label(code: str) -> str:
    return _label_referentiel(MODES_LIVRAISON, code)


def regime_tva_label(code: str) -> str:
    return _label_referentiel(REGIMES_TVA, code)


# ── Couleur d'un état affiché en badge (widgets d'accueil) ──────────────
# Un état machine ou une appréciation se lit à sa couleur avant son texte.
# Vocabulaire fermé, traduit en couleur du thème par mysifa_accueil.js :
#   ok      → --success   la machine produit, le score est bon
#   warn    → --warn      état intermédiaire (calage, changement, planifié)
#   danger  → --danger    arrêt, score critique
#   neutre  → --muted     éteinte, libre, sans objet
# L'arrêt est en danger et non en warn : --warn est un bleu dans Ambre, un
# arrêt y aurait passé pour une information (arbitrage du 11/10/2026).
TONS_ETAT = ("ok", "warn", "danger", "neutre")

# Taux de TVA proposés sur une note de frais (Mon coffre). Taux légaux
# français : changent par la loi, pas par un réglage de la compta. 2,1 % :
# médicaments remboursables et presse (ticket de pharmacie). Les taux propres
# aux DOM et à la Corse n'y sont pas : à ajouter si des salariés s'y déplacent.
NDF_TAUX_TVA = (20.0, 10.0, 5.5, 2.1, 0.0)
# Scan des justificatifs de note de frais : Claude lit le ticket et pré-remplit
# le formulaire, que le salarié vérifie avant d'envoyer. Coupure sans
# redéploiement : NDF_SCAN_IA_ACTIVE=0 (la saisie à la main reste).
NDF_SCAN_IA_ACTIVE = os.getenv("NDF_SCAN_IA_ACTIVE", "1") not in ("0", "false", "False")
NDF_SCAN_IA_MODELE = os.getenv("NDF_SCAN_IA_MODELE", "claude-opus-5-5")

TONS_STATUT_MACHINE = {
    "production": "ok",
    "calage": "warn",
    "changement": "warn",
    "nettoyage": "warn",
    "autre": "warn",
    "arret": "danger",
    "eteinte": "neutre",
    "en_dev": "neutre",
}

TONS_ETAT_ATELIER = {
    "prod": "ok",
    "planifie": "warn",
    "libre": "neutre",
}

# Couleur des appréciations du score de saisie (historique.py) → ton.
TONS_COULEUR_SANITY = {"success": "ok", "warn": "warn", "danger": "danger"}


def ton_statut_machine(statut_key: str) -> str:
    return TONS_STATUT_MACHINE.get(statut_key or "", "neutre")


def ton_etat_atelier(etat: str) -> str:
    return TONS_ETAT_ATELIER.get(etat or "", "neutre")


def ton_couleur_sanity(couleur: str) -> str:
    return TONS_COULEUR_SANITY.get(couleur or "", "neutre")


# ── EUDR (règlement UE 2023/1115) — questionnaire fournisseurs ─────────────
# Choix proposés dans le formulaire fournisseur (portail /portail/eudr/<jeton>).
# Clé stockée en base → libellé dans chaque langue du formulaire (en, fr, es)
# et libellé court montré dans MyQualité (« court »).
EUDR_LANGUES = ("en", "fr", "es")


def _c(en: str, fr: str, es: str, court: str | None = None) -> dict:
    return {"en": en, "fr": fr, "es": es, "court": court or fr}


EUDR_CHOIX = {
    "etablissement": {
        "eu": _c("Established in the European Union", "Établie dans l'Union européenne",
                 "Establecida en la Unión Europea", "Établi dans l'UE"),
        "non_eu": _c("Established outside the European Union", "Établie hors de l'Union européenne",
                     "Establecida fuera de la Unión Europea", "Établi hors UE"),
    },
    "perimetre": {
        "oui": _c("Yes, all of them", "Oui, tous", "Sí, todos", "Oui, tous"),
        "partiel": _c("Some of them", "Une partie seulement", "Solo una parte", "En partie"),
        "non": _c("No", "Non", "No"),
        "ne_sait_pas": _c("Not determined yet", "Pas encore déterminé", "Aún no determinado"),
    },
    "role": {
        "operateur": _c(
            "Operator — we place the products on the EU market and file due diligence statements",
            "Opérateur — nous mettons les produits sur le marché de l'UE et déposons les déclarations de diligence raisonnée",
            "Operador — comercializamos los productos en el mercado de la UE y presentamos las declaraciones de diligencia debida",
            "Opérateur — dépose les DDS"),
        "aval": _c(
            "Downstream operator — we rely on our suppliers' statements",
            "Opérateur en aval — nous nous appuyons sur les déclarations de nos fournisseurs",
            "Operador posterior — nos basamos en las declaraciones de nuestros proveedores",
            "Opérateur en aval — s'appuie sur les DDS amont"),
        "commercant": _c("Trader — we resell without transformation",
                         "Commerçant — nous revendons sans transformation",
                         "Comerciante — revendemos sin transformación",
                         "Commerçant — revend sans transformer"),
        "non_concerne": _c("Not concerned", "Non concerné", "No afectado"),
        "ne_sait_pas": _c("Not determined yet", "Pas encore déterminé", "Aún no determinado"),
    },
    "transmission": {
        "bl": _c("On the delivery note", "Sur le bon de livraison", "En el albarán de entrega"),
        "facture": _c("On the invoice", "Sur la facture", "En la factura"),
        "edi": _c("By EDI", "Par EDI", "Por EDI"),
        "portail": _c("Through a customer portal", "Via un portail client", "A través de un portal de cliente", "Via un portail"),
        "email": _c("By email, per shipment", "Par email, à chaque envoi", "Por correo electrónico, en cada envío"),
        "autre": _c("Other (please specify)", "Autre (à préciser)", "Otro (especificar)", "Autre"),
        "ne_sait_pas": _c("Not determined yet", "Pas encore déterminé", "Aún no determinado"),
    },
    "ref_par_livraison": {
        "oui": _c("Yes", "Oui", "Sí"),
        "non": _c("No", "Non", "No"),
        "ne_sait_pas": _c("Not determined yet", "Pas encore déterminé", "Aún no determinado"),
    },
    "geolocalisation": {
        "oui": _c("Yes, available now", "Oui, disponible dès maintenant", "Sí, disponible ahora", "Oui, disponible"),
        "en_cours": _c("Being collected", "En cours de collecte", "En proceso de recopilación"),
        "non": _c("No", "Non", "No"),
        "sans_objet": _c("Not applicable (our supplier files the statement)",
                         "Sans objet (notre fournisseur dépose la déclaration)",
                         "No aplica (nuestro proveedor presenta la declaración)",
                         "Sans objet (DDS amont)"),
    },
}


def eudr_langue(valeur) -> str:
    """Langue du questionnaire : en, fr ou es ; anglais par défaut."""
    v = str(valeur or "").strip().lower()[:2]
    return v if v in EUDR_LANGUES else "en"


# Catégories de la fiche fournisseur (`fournisseurs_fsc.categories`) qui font
# d'un fournisseur un fournisseur de bobines papier : c'est lui que l'EUDR vise.
# Filtre « Bobines papier » de l'onglet EUDR.
EUDR_CATEGORIES_BOBINES = ("frontal", "complexe", "glassine")

# Délai indiqué au fournisseur dans l'email de demande.
EUDR_REPONSE_AVANT = os.getenv("EUDR_REPONSE_AVANT", "2026-11-15")

# Fiche du référentiel RSE (MyQualité) qui porte l'EUDR : affichée dans l'onglet
# EUDR et liée aux PDF de réponses déposés dans Ressources fournisseurs.
# Retrouvée par son acronyme, la fiche étant créée et éditée dans l'appli.
EUDR_REF_ACRONYME = os.getenv("EUDR_REF_ACRONYME", "EUDR")


def eudr_libelle(champ: str, cle: str | None, langue: str = "court") -> str:
    """Libellé d'un choix EUDR (« court » = MyQualité) ; la clé brute si inconnue."""
    opt = EUDR_CHOIX.get(champ, {}).get(cle or "")
    if not opt:
        return cle or ""
    return opt.get(langue) or opt["court"]

# MyStock › Monitoring — tolérance (en %) en dessous de laquelle un écart de
# quantité entre deux sources (saisie de prod / entrée en stock, BL RVGI /
# sortie de stock) est considéré comme concordant.
MONITORING_TOLERANCE_PCT = float(os.getenv("MONITORING_TOLERANCE_PCT", "2"))
# Une entrée de stock sans n° de dossier se rattache au dernier dossier de même
# référence produit terminé au plus tard N jours avant elle (entrée tardive).
MONITORING_RAPPROCHEMENT_JOURS = int(os.getenv("MONITORING_RAPPROCHEMENT_JOURS", "30"))
# Expédition : une sortie de stock est rapprochée du BL RVGI de même référence
# le plus proche dans le temps, à N jours près, période affichée ou non.
MONITORING_EXPE_FENETRE_JOURS = int(os.getenv("MONITORING_EXPE_FENETRE_JOURS", "7"))

# ─── MyTools — Image et BAT : projets enregistrés ─────────────────
# Image d'origine et vignette de chaque projet : hors de UPLOADS_ROOT (servi
# publiquement sous /uploads/*), lues par l'API seulement, auteur revérifié.
# Surcharge TOOLS_IMAGE_DIR pour que v1 et v2 partagent le même dossier.
TOOLS_IMAGE_DIR = os.getenv("TOOLS_IMAGE_DIR", os.path.join(DATA_DIR, "tools_image"))
TOOLS_IMAGE_TAILLE_MAX_MO = int(os.getenv("TOOLS_IMAGE_TAILLE_MAX_MO", "40"))
TOOLS_IMAGE_VIGNETTE_MAX_KO = int(os.getenv("TOOLS_IMAGE_VIGNETTE_MAX_KO", "400"))
TOOLS_IMAGE_PROJETS_MAX = int(os.getenv("TOOLS_IMAGE_PROJETS_MAX", "300"))

# ─── MyTools — Parapheur (envoi de PDF à signer) ──────────────────
# Documents d'origine et documents scellés : hors de UPLOADS_ROOT, qui est
# servi publiquement sous /uploads/*. Un contrat signé ne se lit que par l'API,
# droits revérifiés. Surcharge PARAPHEUR_DIR pour que v1 et v2 partagent le
# même dossier, comme la base.
PARAPHEUR_DIR = os.getenv("PARAPHEUR_DIR", os.path.join(DATA_DIR, "parapheur"))
PARAPHEUR_TAILLE_MAX_MO = int(os.getenv("PARAPHEUR_TAILLE_MAX_MO", "25"))
PARAPHEUR_SIGNATAIRES_MAX = int(os.getenv("PARAPHEUR_SIGNATAIRES_MAX", "20"))
PARAPHEUR_ECHEANCE_JOURS = int(os.getenv("PARAPHEUR_ECHEANCE_JOURS", "30"))
PARAPHEUR_RELANCE_JOURS = int(os.getenv("PARAPHEUR_RELANCE_JOURS", "3"))
PARAPHEUR_RELANCES_MAX = int(os.getenv("PARAPHEUR_RELANCES_MAX", "5"))
# Lien de signature d'un externe : durée de vie (bornée par l'échéance) et
# nombre de consultations. Une signature ou un refus le révoque.
PARAPHEUR_JETON_JOURS = int(os.getenv("PARAPHEUR_JETON_JOURS", "14"))
PARAPHEUR_JETON_USAGES = int(os.getenv("PARAPHEUR_JETON_USAGES", "30"))
# Nouveaux liens qu'un externe peut se faire renvoyer depuis son Espace, par jour.
PARAPHEUR_LIENS_PAR_JOUR = int(os.getenv("PARAPHEUR_LIENS_PAR_JOUR", "3"))
# Niveau de signature : « simple » (signature électronique simple, seul niveau
# implémenté). Point d'extension eIDAS avancée / qualifiée : NIVEAUX de
# app/services/parapheur_pdf.py.
PARAPHEUR_NIVEAU = os.getenv("PARAPHEUR_NIVEAU", "simple").strip().lower() or "simple"
# Qui peut créer une demande (tous les rôles par défaut ; tout utilisateur peut
# signer ce qu'on lui adresse). Surcharge : PARAPHEUR_ROLES_CREATION="direction,commercial".
_PARAPHEUR_CREATION_ENV = [r.strip() for r in os.getenv("PARAPHEUR_ROLES_CREATION", "").split(",") if r.strip()]
ROLES_PARAPHEUR_CREATION = frozenset(_PARAPHEUR_CREATION_ENV) if _PARAPHEUR_CREATION_ENV else (
    ASSIGNABLE_ROLES | {ROLE_SUPERADMIN, ROLE_ADMINISTRATION})
# Qui voit toutes les demandes, pas seulement les siennes.
ROLES_PARAPHEUR_SUPERVISION = frozenset({ROLE_SUPERADMIN, ROLE_DIRECTION})

# ─── MyTools › Étiquettes — chaîne d'impression ─────────────────────
# Ports qu'un profil d'imprimante peut viser en impression réseau directe
# depuis le serveur (socket brute, comme l'agent local). Liste fermée : le
# serveur ne doit pas servir à joindre n'importe quel service d'un réseau.
ETIQ_PORTS_RESEAU = tuple(
    int(p) for p in os.getenv("ETIQ_PORTS_RESEAU", "9100").split(",") if p.strip().isdigit()
)
# Délai de connexion et d'envoi à l'imprimante, en secondes.
ETIQ_TIMEOUT_RESEAU_S = float(os.getenv("ETIQ_TIMEOUT_RESEAU_S", "4"))
# Taille maximale d'un rendu (PDF ou image) envoyé par un poste traça, en octets.
ETIQ_RENDU_MAX_OCTETS = int(os.getenv("ETIQ_RENDU_MAX_OCTETS", str(8 * 1024 * 1024)))
# Modes d'envoi proposés à l'opérateur (clé → libellé).
ETIQ_MODES_ENVOI = {
    "auto": "Automatique",
    "reseau": "Réseau direct (port 9100)",
    "agent": "Agent local",
    "navigateur": "Zebra Browser Print",
    "fichier": "Fichier à télécharger",
    "pdf": "PDF",
}

# ─── Outils de découpe — formes de fiche technique ────────────────
# Formes de la fiche technique (outil1/2/3_forme, saisies dans Access) qui
# désignent un outil de découpe montable : c'est cet outil que le conducteur
# confirme au démarrage du dossier. Comparaison sans accent ni casse, sur le
# début du mot. « Sheeter » en est volontairement absent : c'est un autre poste.
FORMES_OUTIL_DECOUPE = ("plaque", "special")

# ─── MyCompta — comparaison factures RVGI / grand-livre CW ──────────
# L'analyse des ventes RVGI donne le HT, le grand-livre clients de CW le TTC :
# une facture est concordante quand TTC = HT × (1 + taux) pour l'un des taux
# légaux, à la tolérance près (arrondis de TVA calculés ligne par ligne).
COMPTA_CMP_TAUX_TVA = NDF_TAUX_TVA
COMPTA_CMP_TOLERANCE = float(os.getenv("COMPTA_CMP_TOLERANCE", "0.05"))
# Journal des ventes dans le grand-livre CW : seules ses lignes sont des
# factures ou des avoirs (VIO = règlements, à ignorer).
COMPTA_CMP_JOURNAL_VENTES = os.getenv("COMPTA_CMP_JOURNAL_VENTES", "VE")


# ── Accord OF / fiche technique (app/services/of_fiche_accord.py) ──────
# Familles de matière reconnues dans les libellés libres d'Access : un OF en
# « PP 95µ BLANC MAT » et une fiche en « VELIN H400 » ne parlent pas du même
# support. Un libellé qui ne tombe dans aucune famille, ou dans deux, ne
# permet pas de conclure : aucun écart n'est alors signalé sur la matière.
FAMILLES_MATIERE = {
    "pp": ("pp", "polypro", "polypropylene", "synthetique"),
    "pe": ("pe", "polyethylene"),
    "pet": ("pet", "polyester"),
    "velin": ("velin",),
    "thermique": ("thermique", "therm", "thermo"),
    "couche": ("couche", "coated"),
    "kraft": ("kraft",),
}
# Écart de format toléré entre l'OF et la fiche, en mm.
ACCORD_FORMAT_TOLERANCE_MM = float(os.getenv("ACCORD_FORMAT_TOLERANCE_MM", "1.5"))
# Écart relatif toléré sur la quantité au mille.
ACCORD_QAM_TOLERANCE = float(os.getenv("ACCORD_QAM_TOLERANCE", "0.01"))
# Pas d'une dent de cylindre, en mm (1/8 de pouce). L'éditeur de fiche en
# déduit le nombre d'avance d'un outil : dents × pas ÷ longueur du module.
FICHE_PAS_DENT_MM = float(os.getenv("FICHE_PAS_DENT_MM", "3.175"))
# Référence de dossier tapée au planning pour réserver un créneau avant
# d'avoir le numéro (« ???? », « XXXXXXX ») : aucun chiffre, aucun mot.
# Création d'OF : affichée « Réservation · numéro à venir », remplacée par le
# numéro de l'OF quand on les relie.
REFERENCE_A_VENIR_MOTIF = os.getenv("REFERENCE_A_VENIR_MOTIF", r"[\s?xX.*_#/\-]*")
# Une réservation qui passe en machine dans ce nombre de jours sans commande
# est signalée urgente (Dossiers sans OF › Réservations, 29/11/2026).
RESERVATION_URGENCE_JOURS = int(os.getenv("RESERVATION_URGENCE_JOURS", "7"))
# Liste des OF (09/12/2026) : un OF dont la dernière date (création, ou fin de
# son dernier dossier) précède ce jour n'est plus « à traiter » — non planifié
# ou retour de prod en attente, il passe dans « Archives ». Les OF d'avant
# MySifa ont eu leur retour de prod dans Access.
OF_SUIVI_DEPUIS = os.getenv("OF_SUIVI_DEPUIS", "2026-12-01")
# Phase de test (23/12/2026) : un OF saisi dans MySifa l'est aussi dans Access,
# qui fait foi (of_comparaison.py). À 0 le jour où les OF ne se créent plus que
# dans MySifa.
OF_ACCESS_FAIT_FOI = os.getenv("OF_ACCESS_FAIT_FOI", "1").strip() not in ("0", "false", "non", "")
# Même numéro et même produit : jusqu'à cet écart relatif de quantité, la
# saisie MySifa et l'OF d'Access sont le même OF (Marché 798 : 1 à 8 %).
OF_ACCESS_ECART_QTE = float(os.getenv("OF_ACCESS_ECART_QTE", "0.1"))
# Retour de prod proposé depuis les saisies (11/12/2026) : au-delà de cet
# écart relatif avec le théorique de l'OF, la valeur est signalée à vérifier.
OF_RETOUR_ECART_ALERTE = float(os.getenv("OF_RETOUR_ECART_ALERTE", "0.2"))
# Lecture du retour de prod sur le scan de l'OF papier (11/12/2026) : cases
# vertes manuscrites lues par le modèle, une fois par scan (of_scan_lectures).
OF_SCAN_LECTURE_ACTIVE = os.getenv("OF_SCAN_LECTURE_ACTIVE", "1") not in ("0", "false", "False")
OF_SCAN_LECTURE_MODELE = os.getenv("OF_SCAN_LECTURE_MODELE", "claude-sonnet-5-5")

# ─── MyAO › Prospects fournisseurs (30/11/2026) ─────────────────────
# Recherche IA d'une société : Claude cherche sur le web, lit son site et
# propose une fiche brouillon, validée à la main avant enregistrement.
PROSPECTS_IA_MODELE = os.getenv("PROSPECTS_IA_MODELE", "claude-opus-5-5")
PROSPECTS_IA_RECHERCHES_MAX = int(os.getenv("PROSPECTS_IA_RECHERCHES_MAX", "6"))
PROSPECTS_IA_LECTURES_MAX = int(os.getenv("PROSPECTS_IA_LECTURES_MAX", "6"))
# Ce que fait l'entreprise, donné à l'IA pour juger la pertinence d'un
# prospect et rédiger l'email de premier contact.
PROSPECTS_ACTIVITE_SOCIETE = os.getenv(
    "PROSPECTS_ACTIVITE_SOCIETE",
    "fabricant français d'étiquettes adhésives en bobines (impression flexo et numérique) ; "
    "achète des complexes adhésifs, papiers et films, colles, encres, mandrins et machines de transformation",
)
# Les statuts d'un prospect (pipeline) sont un référentiel en base :
# table `prospect_statuts`, éditable depuis la section Prospects.
# Types d'échange du journal d'un prospect : (code, libellé).
PROSPECT_TYPES_ECHANGE = (
    ("email", "Email envoyé"),
    ("appel", "Appel"),
    ("note", "Note"),
    ("rencontre", "Rencontre / salon"),
    ("echantillon", "Échantillon reçu"),
)
# Objectif de l'email de contact : (code, libellé, consigne donnée à l'IA).
PROSPECT_OBJECTIFS_EMAIL = (
    ("presentation", "Présentation", "se présenter et demander le catalogue"),
    ("echantillon", "Demande d'échantillon", "demander des échantillons des produits cités, pour essai sur nos machines"),
    ("tarif", "Demande de tarif", "demander une offre de prix, les minimums de commande et les délais de livraison en France"),
    ("fiche_technique", "Fiche technique", "demander les fiches techniques et les certificats (FSC, ISO) des produits cités"),
)
# Niveau de confiance d'une fiche (homonymies fréquentes).
PROSPECT_CONFIANCES = (
    ("haute", "Confiance haute"),
    ("moyenne", "Confiance moyenne"),
    ("basse", "Confiance basse"),
)
# Langues proposées pour l'email de premier contact : (code, libellé).
PROSPECT_LANGUES = (
    ("en", "Anglais"), ("fr", "Français"), ("es", "Espagnol"), ("it", "Italien"),
    ("de", "Allemand"), ("pt", "Portugais"), ("tr", "Turc"), ("zh", "Chinois"),
)


def prospect_referentiels() -> dict:
    """Confiances, langues et types d'échange des prospects, pour l'API et la page."""
    return {
        "types_echange": [{"code": c, "libelle": l} for c, l in PROSPECT_TYPES_ECHANGE],
        "objectifs_email": [{"code": c, "libelle": l} for c, l, _ in PROSPECT_OBJECTIFS_EMAIL],
        "confiances": [{"code": c, "libelle": l} for c, l in PROSPECT_CONFIANCES],
        "langues": [{"code": c, "libelle": l} for c, l in PROSPECT_LANGUES],
    }


# ─── MyStock — contrôles périodiques des produits finis ───────────────────────
# Rapport des valorisations suspectes (unité MySifa différente de l'unité de
# vente RVGI, prix sans rapport avec RVGI, stock sans prix). Tous les
# PF_VALO_ALERTE_JOURS jours, à partir de l'heure dite le jour dit (0 = lundi).
# La boîte expéditrice doit être autorisée à l'envoi par l'application Graph.
PF_VALO_ALERTE_DE = os.getenv("PF_VALO_ALERTE_DE", "logistique@sifa.pro")
PF_VALO_ALERTE_A = [a.strip() for a in os.getenv("PF_VALO_ALERTE_A", "eleconte@sifa.pro").split(",") if a.strip()]
PF_VALO_ALERTE_JOURS = int(os.getenv("PF_VALO_ALERTE_JOURS", "14"))
PF_VALO_ALERTE_JOUR_SEMAINE = int(os.getenv("PF_VALO_ALERTE_JOUR_SEMAINE", "0"))
PF_VALO_ALERTE_HEURE = int(os.getenv("PF_VALO_ALERTE_HEURE", "7"))
# Rapport prix retenu / prix RVGI au-delà duquel une valorisation est suspecte
# (dans les deux sens). Un mille confondu avec une palette fait ×100 et plus ;
# une hausse de tarif normale reste bien en deçà.
PF_VALO_ALERTE_RAPPORT = float(os.getenv("PF_VALO_ALERTE_RAPPORT", "3"))
# Remise en forme hebdomadaire des désignations de produits finis.
PF_LIBELLES_JOUR_SEMAINE = int(os.getenv("PF_LIBELLES_JOUR_SEMAINE", "0"))
PF_LIBELLES_HEURE = int(os.getenv("PF_LIBELLES_HEURE", "5"))
