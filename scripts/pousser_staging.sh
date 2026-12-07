#!/usr/bin/env bash
#
# MySifa — envoie la branche feature courante vers staging, tests compris.
#
#     scripts/pousser_staging.sh 'message_du_commit'
#
# 1. Commit de ce qui est en cours sur la branche feature, push de la branche.
# 2. Fusion avec staging SANS changer de branche (git merge-tree) : ni l'index
#    ni le dossier de travail ne bougent, donc plus de « fatal: stash failed »
#    quand un éditeur lit le dépôt au même moment (21/10/2026).
# 3. La CI locale (scripts/ci_local.sh) tourne sur le résultat EXACT de la
#    fusion, dans un dossier temporaire : c'est ce commit-là que staging
#    recevra, avec les changements des autres. Avant, le push partait en
#    --no-verify et les rouges ne se voyaient que dans l'onglet Actions.
# 4. Vert : push vers staging. Rouge : rien n'est poussé sur staging, la
#    branche feature reste en place, la sortie dit quel test casse.
#
# 5. Staging a bougé pendant les tests (une autre conversation a poussé) : la
#    fusion est refaite sur le nouveau sommet et poussée sans rejouer la CI
#    locale — GitHub la rejoue sur ce commit, et la promotion exige son vert.
#    Avant, le push était refusé et il fallait tout relancer, tests compris.
#    L'étape finale est sous verrou : deux pushes lancés depuis ce poste (même
#    depuis deux worktrees) ne se marchent plus dessus.
#
# Un vrai conflit avec staging arrête tout à l'étape 2 (ou 5).
# Exception, en connaissance de cause : MYSIFA_SANS_TESTS=1 saute l'étape 3.
# Essai à blanc : MYSIFA_ESSAI=1 fusionne et teste sans commit ni push.

set -u
msg=${1:-}
if [ -z "$msg" ]; then echo "Usage : scripts/pousser_staging.sh 'message'"; exit 1; fi

racine=$(git rev-parse --show-toplevel) || exit 1
cd "$racine"
branche=$(git branch --show-current)
echo "→ Dépôt : $(basename "$racine")"
echo "→ Branche : $branche"
case "$branche" in
    feature/*|feat/*) ;;
    *) echo "Pas sur une branche feature (actuellement : $branche). Bascule dessus avant."; exit 1 ;;
esac

echo "→ Changements :"
git status --short
essai=${MYSIFA_ESSAI:-}
if [ -z "$essai" ]; then
    if [ -n "$(git status --porcelain)" ]; then
        git add . && git commit -q -m "$msg" || exit 1
    fi
    git push -q --no-verify -u origin "$branche" || exit 1
fi

echo "→ Fusion avec staging (sans changer de branche)"
git fetch -q origin staging || exit 1
if ! tree=$(git merge-tree --write-tree origin/staging "$branche"); then
    echo "Conflit avec staging — rien n'est poussé. Fichiers :"
    printf '%s\n' "$tree" | sed -n '2,20p'
    exit 1
fi
fusion=$(git commit-tree "$tree" -p origin/staging -p "$branche" -m "$msg") || exit 1

if [ "${MYSIFA_SANS_TESTS:-}" != "1" ]; then
    dossier=$(mktemp -d "${TMPDIR:-/tmp}/mysifa-ci.XXXXXX")
    git worktree add -q --detach "$dossier" "$fusion" || exit 1
    echo "→ CI locale sur le résultat de la fusion (quelques minutes)"
    # L'environnement complet vit dans le dépôt, pas dans le dossier temporaire.
    # Depuis un worktree, .venv-ci est dans le dépôt principal, pas ici.
    principal=$(cd "$(git rev-parse --git-common-dir)/.." && pwd)
    py=""
    for v in "$racine/.venv-ci/bin/python" "$principal/.venv-ci/bin/python"; do
        [ -z "$py" ] && [ -x "$v" ] && py="$v"
    done
    [ -z "$py" ] && echo "  (pas de .venv-ci : lancer scripts/installer_ci_local.sh pour jouer tous les tests)"
    PY_CMD="$py" bash "$dossier/scripts/ci_local.sh"
    code=$?
    git worktree remove --force "$dossier" >/dev/null 2>&1 || true
    if [ $code -ne 0 ]; then
        echo
        echo "CI locale rouge — staging n'a pas été modifié."
        [ -z "$essai" ] && echo "La branche $branche est poussée : corriger, puis relancer ce script."
        exit 1
    fi
fi

if [ -n "$essai" ]; then echo "→ Essai : CI locale verte, rien n'a été poussé."; exit 0; fi

# ─── Verrou du poste ─────────────────────────────────────────────────
# Un dossier (mkdir est atomique, flock n'existe pas sur macOS) dans le .git
# commun à tous les worktrees. Pris seulement pour l'étape finale, quelques
# secondes : les tests de deux conversations tournent toujours en parallèle.
# Un verrou dont le processus est mort, ou vieux de plus de 10 min, est repris.
verrou="$(git rev-parse --git-common-dir)/mysifa-push-staging.lock"
attente=0
until mkdir "$verrou" 2>/dev/null; do
    pid=$(cat "$verrou/pid" 2>/dev/null)
    if { [ -n "$pid" ] && ! kill -0 "$pid" 2>/dev/null; } \
       || [ -n "$(find "$verrou" -maxdepth 0 -mmin +10 2>/dev/null)" ]; then
        rm -rf "$verrou"; continue
    fi
    [ $attente -eq 0 ] && echo "→ Un autre push vers staging est en cours sur ce poste, attente…"
    attente=$((attente + 1))
    [ $attente -gt 300 ] && { echo "Verrou toujours pris après 5 min : $verrou"; exit 1; }
    sleep 1
done
echo $$ > "$verrou/pid"
trap 'rm -rf "$verrou"' EXIT

# ─── Push, avec reprise si staging a bougé ───────────────────────────
tentative=0
until git push -q --no-verify origin "$fusion":refs/heads/staging 2>/dev/null; do
    tentative=$((tentative + 1))
    if [ $tentative -gt 5 ]; then
        echo "Push vers staging refusé 5 fois. Dernière erreur :"
        git push --no-verify origin "$fusion":refs/heads/staging
        exit 1
    fi
    git fetch -q origin staging || exit 1
    if git merge-base --is-ancestor "$branche" origin/staging; then
        echo "→ staging contient déjà $branche : rien à pousser."
        break
    fi
    if ! tree=$(git merge-tree --write-tree origin/staging "$branche"); then
        echo "Staging a bougé pendant les tests et entre maintenant en conflit — rien n'est poussé. Fichiers :"
        printf '%s\n' "$tree" | sed -n '2,20p'
        exit 1
    fi
    fusion=$(git commit-tree "$tree" -p origin/staging -p "$branche" -m "$msg") || exit 1
    echo "→ staging a bougé (autre push) : fusion refaite sur $(git rev-parse --short origin/staging)."
    echo "  Poussée sans rejouer la CI locale : la CI GitHub la rejoue sur ce commit."
done
echo "→ staging sur GitHub : $(git ls-remote origin refs/heads/staging | cut -c1-8)"
echo "→ Sur : $(git branch --show-current)"
