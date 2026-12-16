#!/bin/bash
# promote_v2.sh — Promotion staging v1 → production v2
#
# Étapes :
#  1. Backup DB
#  2. Capture HEAD actuel (pour rollback)
#  3. git pull origin main
#  4. chown sifa (pour que mysifa.service tourne avec les bonnes perms)
#  5. systemctl restart mysifa
#  6. Healthcheck /healthz (15s timeout) → ROLLBACK auto si KO
#  7. Annonce de release dans update_announcements (si NOTES fourni)
#  8. Enregistrement dans promotion_history (toujours — succès, rollback, échec)
#  9. Rotation des sauvegardes promote_*.db (seulement après un succès)
#
# Le tout tourne dans une unité systemd détachée (voir « 0. Lancement
# détaché ») : un redémarrage de v1 pendant la promotion ne la coupe plus.
# Journal de chaque passage : data/logs/promotions/promote_<horodatage>.log
#
# Usage :
#  sudo ./scripts/promote_v2.sh ["Notes de release en HTML"]
#  sudo ./scripts/promote_v2.sh --restaurer
#      Retour arrière : remet v2 sur le code d'avant la dernière promotion
#      réussie (lu dans promotion_history), restart, healthcheck. La base
#      n'est PAS restaurée — les saisies faites depuis sont conservées.
#      origin/main ne bouge pas : la prochaine promotion re-déploie.
#  sudo ./scripts/promote_v2.sh --rotation-simulation
#      Liste les sauvegardes promote_*.db que la rotation supprimerait, sans
#      rien supprimer ni rien promouvoir.
#  sudo ./scripts/promote_v2.sh --rotation
#      Applique la rotation tout de suite, sans promotion. Elle tourne de
#      toute façon à la fin de chaque promotion réussie.
#
# Le bouton /settings sur v1 appelle ce script via sudo.
# Sudoers : sifa peut exécuter ce script sans mot de passe.

set -uo pipefail

# ─── Config ──────────────────────────────────────────────────────────
V2_PATH="/home/sifa/production-saas"
V1_PATH="/home/sifa/production-saas-v1"
DB_PATH="${V2_PATH}/app/data/production.db"
BACKUP_DIR="${V2_PATH}/data/backups"
HEALTHZ_URL="http://localhost:8000/healthz"
# Délai MAXIMUM : on attend tant que le service démarre. Une version qui
# apporte des migrations les joue au boot sur la base de prod (200 Mo) : le
# 14/12/2026, 96 commits d'un coup ont dépassé les 15 s d'avant, la promotion
# a été annulée alors que rien n'était cassé. Un service qui tombe arrête
# l'attente aussitôt (voir verifier_sante).
HEALTHZ_TIMEOUT=300
SERVICE_NAME="mysifa"
APP_USER="sifa"

# Rotation des sauvegardes promote_*.db de BACKUP_DIR (voir
# rotation_sauvegardes). Chaque promotion en écrit une copie complète de la
# base et rien ne les supprimait : 32 Go au 16/12/2026, la moitié du disque.
# On garde les SAUVEGARDES_RECENTES plus récentes, plus la plus ancienne de
# chaque mois sur les SAUVEGARDES_MOIS derniers mois (mois en cours compris).
SAUVEGARDES_RECENTES=20
SAUVEGARDES_MOIS=12
# 1 = la rotation liste ce qu'elle supprimerait sans rien supprimer.
ROTATION_SIMULATION="${ROTATION_SIMULATION:-0}"

NOTES="${1:-}"
# Le mode passe par l'environnement dans l'unité détachée (elle ne reçoit
# aucun argument), par $1 au premier passage.
MODE="${PROMOTE_MODE:-promotion}"
if [[ "$NOTES" == "--restaurer" ]]; then
    MODE="restaurer"
    NOTES=""
elif [[ "$NOTES" == "--rotation-simulation" ]]; then
    MODE="rotation"
    ROTATION_SIMULATION=1
    NOTES=""
elif [[ "$NOTES" == "--rotation" ]]; then
    MODE="rotation"
    NOTES=""
fi

# ─── Helpers ─────────────────────────────────────────────────────────
log()  { printf "[%s] %s\n" "$(date '+%H:%M:%S')" "$*"; }
fail() { log "ERREUR: $*"; exit 1; }

# Le script est lancé par l'API en root (sudo -n). Les opérations git doivent
# tourner sous le user sifa qui détient la clé SSH GitHub
# (/home/sifa/.ssh/id_ed25519). On force aussi HOME via -H : sinon sudo garde
# HOME=/root et ssh ne trouve pas la clé.
gits() {
    sudo -u "${APP_USER}" -H git \
        -c user.name="promote-bot" \
        -c user.email="promote-bot@mysifa.com" \
        "$@"
}

# ─── Historique des promotions ───────────────────────────────────────
# record_promotion <statut> <message>
#   statut : success | rollback | failed
#
# Écrit une ligne dans promotion_history (DB v2) : c'est la trace réelle des
# mises à jour, affichée dans Paramètres › Déploiement › Historique.
# Best-effort — ne doit JAMAIS faire échouer une promotion par ailleurs réussie.
# Les valeurs transitent par l'environnement et sont insérées en paramètres liés
# (jamais d'interpolation SQL) : les sujets de commit et les notes HTML peuvent
# contenir des apostrophes sans rien casser.
# Le CREATE TABLE IF NOT EXISTS rend le script autonome : il fonctionne même si
# la DB v2 n'a pas encore été bootée par un code contenant la migration
# (typiquement sur le chemin de rollback, où l'ancien code est restauré).
record_promotion() {
    PH_DB="$DB_PATH" \
    PH_STATUT="$1" \
    PH_MESSAGE="$2" \
    PH_STARTED="${STARTED_AT:-}" \
    PH_VAVANT="${VERSION_AVANT:-}" \
    PH_VAPRES="${NEW_VERSION:-}" \
    PH_HAVANT="${PREV_HEAD:-}" \
    PH_HAPRES="${NEW_HEAD:-}" \
    PH_NOTES="${NOTES:-}" \
    PH_COMMITS="${COMMITS_RAW:-}" \
    python3 - <<'PYEOF' 2>/dev/null || log "    Historique non enregistre (python/sqlite KO)"
import json, os, sqlite3
from datetime import datetime

commits = []
for line in (os.environ.get("PH_COMMITS") or "").splitlines():
    if not line.strip():
        continue
    parts = line.split("|", 3)
    if len(parts) == 4:
        commits.append({
            "hash": parts[0], "author": parts[1],
            "date": parts[2], "subject": parts[3],
        })

now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
con = sqlite3.connect(os.environ["PH_DB"], timeout=10)
con.execute("""
    CREATE TABLE IF NOT EXISTS promotion_history (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        started_at     TEXT NOT NULL,
        finished_at    TEXT,
        statut         TEXT NOT NULL DEFAULT 'success',
        version_avant  TEXT,
        version_apres  TEXT,
        head_avant     TEXT,
        head_apres     TEXT,
        commits_count  INTEGER NOT NULL DEFAULT 0,
        commits        TEXT,
        notes          TEXT,
        declencheur    TEXT DEFAULT 'promote-bot',
        message        TEXT
    )
""")
con.execute(
    """INSERT INTO promotion_history
       (started_at, finished_at, statut, version_avant, version_apres,
        head_avant, head_apres, commits_count, commits, notes,
        declencheur, message)
       VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
    (
        os.environ.get("PH_STARTED") or now,
        now,
        os.environ.get("PH_STATUT") or "success",
        os.environ.get("PH_VAVANT") or None,
        os.environ.get("PH_VAPRES") or None,
        (os.environ.get("PH_HAVANT") or "")[:40] or None,
        (os.environ.get("PH_HAPRES") or "")[:40] or None,
        len(commits),
        json.dumps(commits, ensure_ascii=False),
        os.environ.get("PH_NOTES") or None,
        "promote-bot",
        os.environ.get("PH_MESSAGE") or None,
    ),
)
con.commit()
con.close()
PYEOF
}

# ─── Rotation des sauvegardes ────────────────────────────────────────
# taille_lisible <octets> : « 812.4 Mo » ou « 31.7 Go ».
taille_lisible() {
    awk -v o="$1" 'BEGIN {
        if (o >= 1073741824) printf "%.1f Go", o / 1073741824
        else printf "%.1f Mo", o / 1048576
    }'
}

# rotation_sauvegardes [sauvegarde_a_garder]
#
# Supprime les sauvegardes promote_AAAAMMJJ_HHMMSS.db de BACKUP_DIR qui ne sont
# ni parmi les SAUVEGARDES_RECENTES plus récentes, ni la plus ancienne de leur
# mois sur les SAUVEGARDES_MOIS derniers mois. La date est lue dans le NOM du
# fichier, pas dans sa date de modification. Tout fichier dont le nom n'a pas
# exactement cette forme est ignoré : rien d'autre dans le dossier, et aucun
# autre dossier, n'est jamais touché.
#
# Le fichier passé en argument (la sauvegarde de la promotion en cours) est
# conservé quoi qu'il arrive. Appelée seulement une fois la promotion réussie
# et enregistrée : avant, la sauvegarde peut encore servir au rollback.
#
# Best-effort : retourne toujours 0, une suppression qui échoue est journalisée
# et ne fait pas échouer la promotion.
rotation_sauvegardes() {
    local garder="${1:-}" nom f i n seuil an mois mois_f mois_prec="" garde
    local fichiers=() a_supprimer=()
    [[ -n "$garder" ]] && garder=$(basename "$garder")

    if [[ ! -d "$BACKUP_DIR" ]]; then
        log "    Dossier absent : $BACKUP_DIR — rien à faire"
        return 0
    fi

    # Le glob sort dans l'ordre du nom, donc chronologique : les noms ont
    # tous la même forme et ne diffèrent que par leurs chiffres.
    for f in "$BACKUP_DIR"/promote_*.db; do
        [[ -f "$f" && ! -L "$f" ]] || continue
        nom=$(basename "$f")
        [[ "$nom" =~ ^promote_[0-9]{8}_[0-9]{6}\.db$ ]] || continue
        fichiers+=("$nom")
    done
    n=${#fichiers[@]}

    # Premier mois retenu : le mois en cours moins (SAUVEGARDES_MOIS - 1).
    an=$(date +%Y)
    mois=$(( 10#$(date +%m) - SAUVEGARDES_MOIS + 1 ))
    while (( mois < 1 )); do mois=$(( mois + 12 )); an=$(( an - 1 )); done
    seuil=$(printf '%04d%02d' "$an" "$mois")

    for (( i = 0; i < n; i++ )); do
        nom=${fichiers[i]}
        garde=0
        (( i >= n - SAUVEGARDES_RECENTES )) && garde=1
        mois_f=${nom:8:6}
        # Parcours du plus ancien au plus récent : le premier fichier d'un
        # mois est le plus ancien de ce mois.
        if [[ "$mois_f" != "$mois_prec" ]]; then
            mois_prec=$mois_f
            (( 10#$mois_f >= 10#$seuil )) && garde=1
        fi
        [[ "$nom" == "$garder" ]] && garde=1
        (( garde )) || a_supprimer+=("$nom")
    done

    local conservees=$(( n - ${#a_supprimer[@]} ))
    log "    Politique : ${SAUVEGARDES_RECENTES} plus récentes + la plus ancienne de chaque mois depuis ${seuil:4:2}/${seuil:0:4}"
    if (( ${#a_supprimer[@]} == 0 )); then
        log "    Rien à supprimer : ${n} sauvegarde(s), toutes conservées"
        return 0
    fi

    local taille total=0 supprimees=0 echecs=0
    for nom in "${a_supprimer[@]}"; do
        f="${BACKUP_DIR}/${nom}"
        taille=$(wc -c < "$f" 2>/dev/null | tr -d '[:space:]')
        taille=${taille:-0}
        if [[ "$ROTATION_SIMULATION" == "1" ]]; then
            log "    serait supprimée : ${nom} ($(taille_lisible "$taille"))"
        elif rm -- "$f" 2>/dev/null; then
            log "    supprimée : ${nom} ($(taille_lisible "$taille"))"
        else
            log "    suppression impossible : ${nom}"
            echecs=$(( echecs + 1 ))
            continue
        fi
        supprimees=$(( supprimees + 1 ))
        total=$(( total + taille ))
    done

    if [[ "$ROTATION_SIMULATION" == "1" ]]; then
        log "    SIMULATION : ${supprimees} sauvegarde(s) seraient supprimées, $(taille_lisible "$total") libérés ; ${conservees} conservée(s). Rien n'a été supprimé."
    else
        log "    ${supprimees} sauvegarde(s) supprimée(s), $(taille_lisible "$total") libérés ; ${conservees} conservée(s)"
        (( echecs > 0 )) && log "    ${echecs} suppression(s) en échec : fichiers laissés en place"
    fi
    return 0
}

# ─── 0. Lancement détaché ────────────────────────────────────────────
# Pourquoi : le bouton de v1 lance ce script comme enfant du service
# mysifa-v1. Si v1 redémarre pendant la promotion — typiquement le cron qui
# récupère un push sur staging —, systemd tue tout ce que le service a lancé,
# ce script compris. Constaté le 26/11/2026 : SIGTERM (code -15) à l'étape
# 4/7, origin/main et les fichiers de v2 déjà avancés, mais le restart de
# mysifa jamais fait — la prod tournait l'ancien code avec les nouveaux
# fichiers sur disque.
#
# Remède : premier passage (le « lanceur »), le script se relance lui-même
# dans une unité systemd transitoire, hors de l'arbre de v1, puis se contente
# de suivre le journal pour le streamer au navigateur. Si v1 redémarre, seul
# le lanceur meurt : la promotion va au bout, et la page reprend le suivi via
# GET /api/promote/journal. Le lanceur tourne déjà en root (sudo), il peut
# donc appeler systemd-run sans aucune ligne de sudoers en plus.
#
# Le journal se termine toujours par « [promotion terminee - code N] » (trap
# EXIT) : c'est ce marqueur que lisent le lanceur et l'API pour savoir que
# c'est fini, et avec quel code.
#
# Sans systemd-run (poste de dev), le script tourne au premier plan comme avant.
LOG_DIR="${V2_PATH}/data/logs/promotions"
VERROU="${LOG_DIR}/.verrou"
SUIVI_MAX=900
JOURNAUX_GARDES=30

# suivre <journal> : streame le journal sur stdout jusqu'au marqueur de fin,
# puis sort avec le code qu'il porte. Le marqueur est lu AVANT la taille :
# comme il est la dernière écriture, tout ce qui précède est donc affiché.
suivre() {
    local journal="$1" pos=0 taille code debut
    debut=$(date +%s)
    while :; do
        code=$(grep -aoE '^\[promotion terminee - code [0-9]+\]' "$journal" 2>/dev/null \
               | tail -1 | grep -oE '[0-9]+')
        taille=$(wc -c < "$journal" 2>/dev/null || echo "$pos")
        taille=${taille//[[:space:]]/}
        if (( taille > pos )); then
            tail -c +$((pos + 1)) "$journal" | head -c $((taille - pos))
            pos=$taille
        fi
        if [[ -n "$code" ]]; then return "$code"; fi
        if (( $(date +%s) - debut > SUIVI_MAX )); then
            log "Suivi interrompu après ${SUIVI_MAX} s. La promotion continue de son côté :"
            log "son journal reste lisible dans Paramètres › Déploiement."
            return 3
        fi
        sleep 1
    done
}

# ─── Mode rotation seule (--rotation-simulation / --rotation) ────────
# Ni unité détachée ni promotion : la rotation, au premier plan, puis sortie.
# La vraie suppression prend le verrou des promotions, pour ne jamais tourner
# pendant l'une d'elles ; la simulation ne touche à rien, verrou compris.
if [[ "$MODE" == "rotation" ]]; then
    if [[ "$ROTATION_SIMULATION" != "1" ]]; then
        mkdir -p "$LOG_DIR" || fail "Dossier de journal impossible à créer : $LOG_DIR"
        exec 9>"$VERROU"
        if command -v flock >/dev/null 2>&1; then
            flock -n 9 || fail "Une promotion est en cours : relancer la rotation après sa fin."
        fi
    fi
    log "Rotation des sauvegardes de ${BACKUP_DIR}"
    rotation_sauvegardes
    exit 0
fi

if [[ -z "${PROMOTE_DETACHE:-}" ]] && command -v systemd-run >/dev/null 2>&1; then
    mkdir -p "$LOG_DIR" || fail "Dossier de journal impossible à créer : $LOG_DIR"
    # Refus immédiat si une promotion tourne déjà : sans ça, la seconde
    # créerait un journal plus récent que celui de la promotion en cours, et
    # la page suivrait le mauvais. L'unité reprend le verrou pour de bon.
    exec 9>"$VERROU"
    if ! flock -n 9; then
        fail "Une promotion est déjà en cours. Attendre sa fin : son journal
       s'affiche dans Paramètres › Déploiement."
    fi
    exec 9>&-

    TS=$(date '+%Y%m%d_%H%M%S')
    JOURNAL="${LOG_DIR}/promote_${TS}.log"
    # Les notes passent par un fichier, pas par la ligne de commande :
    # systemd interprète les « % » d'une ligne d'ExecStart, et une note de
    # release peut très bien en contenir.
    NOTES_FICHIER="${LOG_DIR}/promote_${TS}.notes"
    : > "$JOURNAL" && chmod 644 "$JOURNAL"
    printf '%s' "$NOTES" > "$NOTES_FICHIER"
    # L'unité exécute une COPIE du script : bash lit son fichier au fil de
    # l'exécution, et le cron de v1 peut réécrire scripts/promote_v2.sh par
    # un git pull pendant que la promotion tourne.
    COPIE="${LOG_DIR}/promote_${TS}.sh"
    # Échec avant le départ de l'unité : on clôt le journal nous-mêmes, sinon
    # la page le croirait « en cours » pendant dix minutes.
    clore() { printf '[promotion terminee - code 1]\n' >> "$JOURNAL"; fail "$*"; }
    cp "$(readlink -f "$0")" "$COPIE" || clore "Copie du script impossible : $COPIE"
    UNITE="mysifa-promote-${TS}"
    if ! systemd-run --quiet --collect --no-block --unit="$UNITE" \
            --setenv=PROMOTE_DETACHE=1 \
            --setenv=PROMOTE_JOURNAL="$JOURNAL" \
            --setenv=PROMOTE_NOTES="$NOTES_FICHIER" \
            --setenv=PROMOTE_MODE="$MODE" \
            --setenv=ROTATION_SIMULATION="$ROTATION_SIMULATION" \
            /bin/bash "$COPIE"; then
        clore "systemd-run a refusé de lancer la promotion (unité ${UNITE})."
    fi
    log "Promotion lancée dans l'unité ${UNITE}"
    suivre "$JOURNAL"
    exit $?
fi

if [[ -n "${PROMOTE_DETACHE:-}" ]]; then
    exec >>"$PROMOTE_JOURNAL" 2>&1
    trap 'printf "[promotion terminee - code %s]\n" "$?"' EXIT
    NOTES=$(cat "$PROMOTE_NOTES" 2>/dev/null || true)
    rm -f "$PROMOTE_NOTES"
    # La copie peut disparaître du disque : bash garde le fichier ouvert.
    case "$0" in "$LOG_DIR"/promote_*.sh) rm -f "$0" ;; esac
fi

mkdir -p "$LOG_DIR"
exec 9>"$VERROU"
if command -v flock >/dev/null 2>&1; then
    flock -n 9 || fail "Une promotion est déjà en cours."
fi

# Ménage : on garde les ${JOURNAUX_GARDES} derniers journaux.
ls -1t "$LOG_DIR"/promote_*.log 2>/dev/null | tail -n +$((JOURNAUX_GARDES + 1)) | xargs -r rm -f

cd "$V2_PATH" || fail "V2_PATH introuvable : $V2_PATH"
mkdir -p "$BACKUP_DIR"

TIMESTAMP=$(date '+%Y%m%d_%H%M%S')
BACKUP_FILE="${BACKUP_DIR}/promote_${TIMESTAMP}.db"
STARTED_AT=$(date '+%Y-%m-%dT%H:%M:%S')
COMMITS_RAW=""

# ─── Santé de v2 ─────────────────────────────────────────────────────
# verifier_sante : /healthz puis test de fumée. Pose HEALTHZ_OK=1 si tout
# répond. Partagé par la promotion et la restauration.
verifier_sante() {
    HEALTHZ_OK=0
    local i
    local etat
    for i in $(seq 1 $HEALTHZ_TIMEOUT); do
        sleep 1
        if curl -sf --max-time 3 "$HEALTHZ_URL" 2>/dev/null | grep -q '"status":"ok"'; then
            HEALTHZ_OK=1
            log "    OK après ${i}s"
            break
        fi
        # Service tombé (erreur d'import, migration qui lève) : inutile
        # d'attendre, il ne répondra plus.
        etat=$(systemctl is-active "$SERVICE_NAME" 2>/dev/null)
        if [[ "$etat" != "active" && "$etat" != "activating" ]]; then
            log "    Service ${SERVICE_NAME} ${etat} après ${i}s"
            journalctl -u "$SERVICE_NAME" --no-pager -n 15 2>/dev/null | sed 's/^/      | /'
            break
        fi
        (( i % 15 == 0 )) && log "    ... ${i}s, démarrage en cours (migrations ?)"
    done
    # /healthz ne verifie que la base. Une erreur d'import dans un router ou
    # une fonction de rendu qui leve laisse l'application demarrer, /healthz
    # dire "ok", et chaque page renvoyer un 500 — sans que le rollback se
    # declenche. D'ou le test de fumee.
    if [[ "$HEALTHZ_OK" == "1" ]]; then
        log "    Test de fumée sur les pages clés"
        local fumee="${V2_PATH}/scripts/fumee.sh" sortie
        if [[ -x "$fumee" ]]; then
            if sortie=$(FUMEE_TIMEOUT=8 "$fumee" "http://localhost:8000" 2>&1); then
                log "    OK — toutes les routes répondent"
            else
                log "    KO — une ou plusieurs pages renvoient une erreur serveur"
                while IFS= read -r ligne; do log "      $ligne"; done <<< "$sortie"
                HEALTHZ_OK=0
            fi
        else
            log "    ignoré (scripts/fumee.sh absent ou non exécutable)"
        fi
    fi
}

# ─── Mode restaurer : retour à la version d'avant la dernière promotion ─
if [[ "$MODE" == "restaurer" ]]; then
    log "Retour à la version précédente"
    log "1/4 Backup DB"
    [[ -f "$DB_PATH" ]] || fail "DB introuvable : $DB_PATH"
    cp "$DB_PATH" "$BACKUP_FILE" || fail "Backup DB échoué"
    log "    OK : $(basename "$BACKUP_FILE")"

    PREV_HEAD=$(gits rev-parse HEAD) || fail "git rev-parse HEAD KO"
    VERSION_AVANT=$(grep -E '^APP_VERSION\s*=' config.py | head -1 | sed -E 's/.*"([^"]+)".*/\1/' || echo "?")
    # La cible : le HEAD d'avant la promotion réussie qui a posé le HEAD
    # actuel. Après une restauration, le HEAD est celui d'une promotion plus
    # ancienne : un second clic remonte donc d'un cran de plus.
    CIBLE=$(PH_DB="$DB_PATH" PH_HEAD="$PREV_HEAD" python3 -c '
import os, sqlite3
con = sqlite3.connect(os.environ["PH_DB"], timeout=10)
row = con.execute(
    "SELECT head_avant FROM promotion_history WHERE statut = ? "
    "AND head_apres = ? AND head_avant IS NOT NULL ORDER BY id DESC LIMIT 1",
    ("success", os.environ["PH_HEAD"]),
).fetchone()
print(row[0] if row else "")
' 2>/dev/null)
    if [[ -z "$CIBLE" ]] || ! gits cat-file -e "${CIBLE}^{commit}" 2>/dev/null; then
        record_promotion "failed" "Restauration impossible : aucune promotion connue pour ${PREV_HEAD:0:7}"
        fail "Aucune promotion réussie n'a posé la version en place (${PREV_HEAD:0:7}) :
       pas de version précédente connue à restaurer."
    fi

    log "2/4 git reset --hard ${CIBLE:0:7} (était ${PREV_HEAD:0:7}, v${VERSION_AVANT})"
    COMMITS_RAW=$(gits log "${CIBLE}..${PREV_HEAD}" --no-merges \
        --pretty=format:'%h|%an|%ad|%s' --date=format:'%Y-%m-%d %H:%M' 2>/dev/null || echo "")
    gits reset --hard "$CIBLE" --quiet || fail "git reset KO"
    NEW_HEAD="$CIBLE"
    NEW_VERSION=$(grep -E '^APP_VERSION\s*=' config.py | head -1 | sed -E 's/.*"([^"]+)".*/\1/' || echo "?")
    chown -R "${APP_USER}:${APP_USER}" "$V2_PATH" || log "    chown a échoué (non-bloquant)"

    log "3/4 systemctl restart ${SERVICE_NAME}"
    systemctl restart "$SERVICE_NAME" || fail "systemctl restart KO"

    log "4/4 Healthcheck ${HEALTHZ_URL} (timeout ${HEALTHZ_TIMEOUT}s)"
    verifier_sante
    if [[ "$HEALTHZ_OK" != "1" ]]; then
        log "    KO — on remet ${PREV_HEAD:0:7}"
        gits reset --hard "$PREV_HEAD" --quiet
        chown -R "${APP_USER}:${APP_USER}" "$V2_PATH"
        systemctl restart "$SERVICE_NAME"
        NEW_HEAD="$PREV_HEAD"; NEW_VERSION="$VERSION_AVANT"
        record_promotion "failed" "Restauration de ${CIBLE:0:7} : healthcheck KO, ${PREV_HEAD:0:7} remis en place"
        fail "La version ${CIBLE:0:7} ne démarre pas correctement : ${PREV_HEAD:0:7} est remis en place."
    fi

    record_promotion "restaure" "Retour de ${PREV_HEAD:0:7} (v${VERSION_AVANT}) a ${CIBLE:0:7} (v${NEW_VERSION}). Base non restauree."
    log ""
    log "==> Version précédente restaurée : ${PREV_HEAD:0:7} → ${CIBLE:0:7} (v${NEW_VERSION})"
    log "    La base n'a pas été touchée. Une nouvelle promotion re-déploiera staging."
    log ""
    log "Rotation des sauvegardes de base"
    rotation_sauvegardes "$BACKUP_FILE"
    exit 0
fi

# ─── 1. Backup DB ────────────────────────────────────────────────────
log "1/7 Backup DB"
if [[ ! -f "$DB_PATH" ]]; then
    fail "DB introuvable : $DB_PATH"
fi
# `.backup` et pas `cp` : la base tourne en WAL, et une copie du seul fichier
# principal pendant que le service écrit peut manquer les dernières
# transactions, voire être incohérente. Repli sur cp si sqlite3 manque.
if command -v sqlite3 >/dev/null 2>&1; then
    sqlite3 "$DB_PATH" ".backup '${BACKUP_FILE}'" || fail "Backup DB échoué"
else
    cp "$DB_PATH" "$BACKUP_FILE" || fail "Backup DB échoué"
fi
log "    OK : $(basename "$BACKUP_FILE")"

# ─── 2. Capture HEAD pour rollback ───────────────────────────────────
log "2/7 Capture HEAD v2 actuel"
PREV_HEAD=$(gits rev-parse HEAD) || fail "git rev-parse HEAD KO"
# Version en place AVANT la promotion — lue ici, car config.py sera écrasé par
# le reset de l'étape 3 (sert à afficher « v2.4.17 → v2.4.18 » dans l'historique).
VERSION_AVANT=$(grep -E '^APP_VERSION\s*=' config.py | head -1 | sed -E 's/.*"([^"]+)".*/\1/' || echo "?")
log "    HEAD avant : ${PREV_HEAD:0:7} (v${VERSION_AVANT})"

# ─── 3. Merge staging → main puis reset v2 sur origin/main ───────────
log "3/7 git fetch + merge staging→main + reset v2"
gits fetch --all --quiet || fail "git fetch KO"

# 3a. La cible : le commit EN PLACE SUR v1, c'est-à-dire celui qu'on a testé.
# Avant le 07/12/2026, la promotion prenait le sommet de staging, et le suivait
# s'il avançait pendant l'attente de la CI : un push lancé pendant une
# promotion partait en production sans être passé par v1, et relançait
# l'attente d'une CI. Repli sur le sommet de staging si v1 est illisible ou si
# son commit n'est pas sur staging (v1 en retard d'un force-push, par exemple).
CIBLE=$(gits rev-parse origin/staging)
TETE_V1=$(gits -C "$V1_PATH" rev-parse HEAD 2>/dev/null || true)
if [[ -n "$TETE_V1" ]] && gits merge-base --is-ancestor "$TETE_V1" origin/staging 2>/dev/null; then
    CIBLE="$TETE_V1"
    EN_AVANCE=$(gits rev-list --count "${CIBLE}..origin/staging" 2>/dev/null || echo 0)
    log "    Cible : ${CIBLE:0:7}, le commit en place sur v1"
    [[ "$EN_AVANCE" -gt 0 ]] && log "    ($EN_AVANCE commit(s) plus récents sur staging restent pour la prochaine promotion)"
else
    log "    v1 illisible : cible = sommet de staging ${CIBLE:0:7}"
fi

DIFF_COUNT=$(gits rev-list --count "origin/main..${CIBLE}" 2>/dev/null || echo "0")
if [[ "$DIFF_COUNT" -gt 0 ]]; then
    log "    $DIFF_COUNT commit(s) à intégrer dans main"

    # Aligner main local sur origin/main, puis AVANCER sur la cible
    gits checkout main --quiet 2>/dev/null || gits checkout -B main origin/main --quiet
    gits reset --hard origin/main --quiet || fail "reset main local KO"

    # Fast-forward, et non merge. `--no-ff` fabriquait ici un commit qui n'a
    # JAMAIS existé sur staging : jamais construit par la CI, donc porteur
    # d'aucun status check. Depuis l'activation du ruleset `protection-main`,
    # GitHub le refuse par construction — sa règle dit mot pour mot « commits
    # must first be pushed to another ref where the checks pass ». Une CI de
    # staging verte n'y changeait rien, et le message d'erreur envoyait
    # chercher le problème du mauvais côté.
    #
    # Le fast-forward pousse le SHA exact du sommet de staging, celui-là même
    # que la CI a validé. C'est aussi plus juste : la production est un
    # pointeur sur un état de staging vérifié, pas une branche qui diverge.
    #
    # Effet de bord voulu : main ne peut plus diverger. Un commit posé
    # directement sur main fait échouer le ff-only — CLAUDE.md l'interdit
    # déjà, ce garde-fou le rend effectif.
    if ! gits merge --ff-only "$CIBLE" --quiet; then
        gits reset --hard "$PREV_HEAD" --quiet
        record_promotion "failed" "main a diverge de staging"
        fail "main a divergé de staging : la promotion n'est plus un simple
       fast-forward.

       Cela veut dire qu'un commit existe sur main sans être sur staging —
       un push direct, ou un correctif appliqué du mauvais côté.

       À faire : ramener ce commit sur staging (git checkout staging &&
       git merge origin/main), attendre le vert de la CI, puis relancer.
       Ne pas rétablir un merge --no-ff : le commit qu'il fabrique n'a
       aucun status check et la règle de branche le refusera."
    fi

    # Le message d'erreur du push est capturé : « droits ? » a coûté vingt
    # minutes de recherche le 1er septembre 2026 là où GitHub disait très
    # exactement ce qui bloquait — une règle de branche, pas une permission.
    #
    # CI encore en cours : on ATTEND au lieu d'echouer. Le 10/09/2026, deux
    # promotions sont tombees parce que le bouton avait ete clique 13 s avant la
    # fin de la CI (~1 min 40) — il n'y avait rien a corriger, seulement a
    # patienter, et c'est au script de le faire. On repousse toutes les
    # CI_ATTENTE_PAS secondes, avec une ligne de log a chaque essai : la
    # reponse est streamee vers le navigateur, un silence prolonge ferait
    # couper la connexion par le proxy.
    CI_ATTENTE_PAS=15
    CI_ATTENTE_MAX=600
    attendu=0
    while :; do
        PUSH_ERR=$(gits push origin main 2>&1)
        PUSH_RC=$?
        if [[ $PUSH_RC -eq 0 ]]; then break; fi
        if ! echo "$PUSH_ERR" | grep -q "Required status check.*in progress"; then break; fi
        if [[ $attendu -ge $CI_ATTENTE_MAX ]]; then break; fi
        [[ $attendu -eq 0 ]] && log "    CI de staging encore en cours — attente du vert (max ${CI_ATTENTE_MAX} s)"
        sleep "$CI_ATTENTE_PAS"
        attendu=$((attendu + CI_ATTENTE_PAS))
        log "    ... ${attendu} s, nouvel essai"
        # On attend le vert de CE commit, même si staging avance entre-temps :
        # le workflow n'annule plus un run quand un push arrive.
    done
    if [[ $PUSH_RC -ne 0 ]]; then
        log "    git push origin main KO — rollback"
        gits reset --hard origin/main --quiet
        echo "$PUSH_ERR" | sed 's/^/    | /'

        if echo "$PUSH_ERR" | grep -q "Required status check"; then
            # Le check est lu sur le commit POUSSÉ. Depuis que la promotion est
            # un fast-forward, ce commit est le sommet de staging : le message
            # ci-dessus décrit donc bien l'état de la CI de staging, et il faut
            # le lire tel quel plutôt que de l'interpréter.
            #
            # GitHub distingue deux cas, et ils n'appellent pas la même chose :
            #   « is in progress » — la CI tourne encore (~1 min 40 sur ce
            #     dépôt). Il n'y a rien à corriger, il faut attendre le vert.
            #   « is expected » / « failing » — la CI est rouge ou absente.
            #
            # Constaté le 1er septembre 2026 : `test_audit_journal.py` échouait
            # sur staging. Corrigé sur staging, la promotion est passée sans
            # toucher à la règle.
            if echo "$PUSH_ERR" | grep -q "in progress"; then
                record_promotion "failed" "CI de staging encore en cours"
                fail "La CI de staging n'a pas fini de tourner.

       Rien n'est cassé : le check obligatoire était encore en cours après
       ${CI_ATTENTE_MAX} s d'attente. Elle prend d'habitude environ 1 min 40 :
       un run en file d'attente chez GitHub, ou un nouveau push sur staging
       pendant l'attente, peut l'allonger.

       À faire : attendre le vert, puis relancer ce script.
       https://github.com/EugeneleconteSIFA/MySifa/actions?query=branch%3Astaging"
            fi
            record_promotion "failed" "CI de staging rouge — promotion refusee"
            fail "Règle de branche sur main : le check obligatoire n'est pas vert
       sur le commit à promouvoir, c'est-à-dire celui en place sur v1.

       La promotion refuse de porter en production du code que les tests
       recalent. Ce n'est pas un blocage à contourner.

       À faire : ouvrir l'onglet Actions sur la branche staging, lire le job
       'verifier', corriger ce qui échoue, pousser sur staging, attendre le vert,
       puis relancer ce script. Ne pas désactiver la règle pour passer outre.
       https://github.com/EugeneleconteSIFA/MySifa/actions?query=branch%3Astaging"
        fi

        record_promotion "failed" "Push origin/main refuse"
        fail "Push origin/main refusé. Le message de GitHub est ci-dessus."
    fi

    log "    origin/main avancé sur ${CIBLE:0:7}"
else
    log "    Rien à merger (le commit de v1 est déjà dans main)"
fi

# 3b. Reset v2 sur origin/main (qui contient maintenant staging)
gits reset --hard origin/main --quiet || fail "git reset KO"
NEW_HEAD=$(gits rev-parse HEAD)
log "    HEAD après : ${NEW_HEAD:0:7}"

if [[ "$PREV_HEAD" == "$NEW_HEAD" ]]; then
    log "Aucun changement à promouvoir. Sortie."
    exit 0
fi

# Lire la version pour les logs (informative)
NEW_VERSION=$(grep -E '^APP_VERSION\s*=' config.py | head -1 | sed -E 's/.*"([^"]+)".*/\1/' || echo "?")

# Figer la liste des commits réellement embarqués dans cette release.
# --no-merges : on écarte les éventuels commits de merge (la promotion elle-même
# est désormais un fast-forward et n'en produit plus),
# qui n'apporte aucune information pour un lecteur humain.
COMMITS_RAW=$(gits log "${PREV_HEAD}..${NEW_HEAD}" --no-merges \
    --pretty=format:'%h|%an|%ad|%s' --date=format:'%Y-%m-%d %H:%M' 2>/dev/null || echo "")

# ─── 4. chown au user applicatif ─────────────────────────────────────
log "4/7 chown -R ${APP_USER}:${APP_USER}"
chown -R "${APP_USER}:${APP_USER}" "$V2_PATH" || log "    chown a échoué (non-bloquant)"

# ─── 5. Restart v2 ───────────────────────────────────────────────────
log "5/7 systemctl restart ${SERVICE_NAME}"
systemctl restart "$SERVICE_NAME" || fail "systemctl restart KO"

# ─── 6. Healthcheck + rollback auto si KO ────────────────────────────
log "6/7 Healthcheck ${HEALTHZ_URL} (timeout ${HEALTHZ_TIMEOUT}s)"
verifier_sante

if [[ "$HEALTHZ_OK" != "1" ]]; then
    log "    KO — ROLLBACK AUTOMATIQUE"
    # Arrêt AVANT de toucher à la base. Le 14/12/2026, la sauvegarde a été
    # recopiée pendant que la nouvelle version jouait encore ses migrations :
    # elle a continué d'écrire dans la base restaurée jusqu'au restart, et
    # son WAL restait à côté d'un fichier principal qui n'était plus le sien.
    log "    Arrêt de ${SERVICE_NAME}"
    systemctl stop "$SERVICE_NAME"
    log "    Restore DB depuis $(basename "$BACKUP_FILE")"
    rm -f "${DB_PATH}-wal" "${DB_PATH}-shm"
    cp "$BACKUP_FILE" "$DB_PATH"
    chown "${APP_USER}:${APP_USER}" "$DB_PATH"
    log "    git reset --hard ${PREV_HEAD:0:7}"
    gits reset --hard "$PREV_HEAD" --quiet
    chown -R "${APP_USER}:${APP_USER}" "$V2_PATH"
    log "    Démarrage ${SERVICE_NAME}"
    systemctl start "$SERVICE_NAME"
    sleep 3

    # Annonce d'échec
    PREV_VERSION=$(grep -E '^APP_VERSION\s*=' config.py | head -1 | sed -E 's/.*"([^"]+)".*/\1/' || echo "?")
    sqlite3 "$DB_PATH" <<SQL_END 2>/dev/null || log "    Annonce d'échec non postée (sqlite KO)"
INSERT INTO update_announcements (scope, titre, message, created_at, created_by, active)
VALUES (
  'global',
  'Promotion annulée',
  '<div style="color:var(--danger);font-size:13px;line-height:1.6">Tentative de promotion vers v${NEW_VERSION} échouée (healthcheck KO). État restauré à v${PREV_VERSION} (commit ${PREV_HEAD:0:7}).</div>',
  datetime('now'),
  'promote-bot',
  1
);
SQL_END

    record_promotion "rollback" "Healthcheck KO apres ${HEALTHZ_TIMEOUT}s — etat restaure a ${PREV_HEAD:0:7} (v${PREV_VERSION})"
    fail "Promotion annulée — état restauré à ${PREV_HEAD:0:7} (v${PREV_VERSION})"
fi

# ─── 7. Annonce de release (si notes fournies) ───────────────────────
if [[ -n "$NOTES" ]]; then
    log "7/7 Annonce de release v${NEW_VERSION}"
    # Construire le HTML de l'annonce selon le template MySifa
    MESSAGE_HTML="<div style=\"font-size:13px;line-height:1.7;color:var(--text2)\">"
    MESSAGE_HTML+="<div style=\"font-size:15px;font-weight:700;color:var(--text);margin-bottom:12px\">Mise à jour — v${NEW_VERSION}</div>"
    MESSAGE_HTML+="<div style=\"margin-bottom:10px;font-weight:600;color:var(--text);font-size:12px;text-transform:uppercase;letter-spacing:.5px\">Notes</div>"
    MESSAGE_HTML+="<div style=\"margin:0 0 14px 0\">${NOTES}</div>"
    MESSAGE_HTML+="<div style=\"margin-top:14px;padding-top:12px;border-top:1px solid var(--border);font-size:11px;color:var(--muted);line-height:1.6\">"
    MESSAGE_HTML+="Dans l'optique d'améliorer constamment l'outil, vos retours sont les bienvenus.<br>"
    MESSAGE_HTML+="Merci de votre confiance.<br>"
    MESSAGE_HTML+="<span style=\"color:var(--text2);font-weight:600\">Eugène</span></div></div>"
    # Échapper les apostrophes pour SQL
    MESSAGE_ESCAPED="${MESSAGE_HTML//\'/\'\'}"
    sqlite3 "$DB_PATH" <<SQL_END 2>/dev/null || log "    Annonce non postée (sqlite KO)"
INSERT INTO update_announcements (scope, titre, message, created_at, created_by, active)
VALUES (
  'global',
  'Mise à jour — v${NEW_VERSION}',
  '${MESSAGE_ESCAPED}',
  datetime('now'),
  'promote-bot',
  1
);
SQL_END
else
    log "7/7 Pas de notes fournies — annonce ignorée"
fi

# ─── 8. Historique de la release ─────────────────────────────────────
log "8/8 Enregistrement dans l'historique des mises à jour"
record_promotion "success" ""

# ─── 9. Rotation des sauvegardes ─────────────────────────────────────
# Ici et pas avant : le healthcheck est passé, plus aucun rollback ne relira
# la sauvegarde. Celle de cette promotion est passée en argument et reste
# en place quoi qu'il arrive.
log "9/9 Rotation des sauvegardes de base"
rotation_sauvegardes "$BACKUP_FILE"

log ""
log "==> Promotion réussie : ${PREV_HEAD:0:7} → ${NEW_HEAD:0:7} (v${NEW_VERSION})"
exit 0
