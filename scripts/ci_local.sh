#!/usr/bin/env bash
#
# Rejoue EXACTEMENT les etapes de .github/workflows/ci.yml, en local.
#
# Pourquoi ce script existe. Le 27/08/2026, la CI a ete livree "verte" alors que
# seuls les TESTS avaient ete verifies — pas les etapes de syntaxe du workflow
# lui-meme. Premier push : rouge, sur un fichier JS mort et casse
# (app/tmp_planning.js) que personne n'avait ouvert depuis des mois.
#
# La lecon n'est pas "mieux relire" : c'est qu'un workflow qu'on ne peut pas
# rejouer en local se verifie en production, une fois sur deux, en public.
#
# Usage : scripts/ci_local.sh
# Code de sortie : 0 si tout passe, 1 sinon.

set -uo pipefail
# Chemin absolu du script AVANT le cd : les travailleurs le rappellent.
SELF="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"
cd "$(dirname "$0")/.."
export PYTHONPATH=.

# Quel Python ? `command -v python3` ne suffit pas sous Windows : l'alias
# d'execution du Microsoft Store repond present puis echoue a l'execution en
# affichant « Python est introuvable ». Toute la CI locale sortait alors KO sur
# un depot parfaitement sain, et le pre-push refusait chaque push (21/09/2026).
# On teste donc l'execution, pas la presence. PY_CMD est exporte : les
# travailleurs relances par xargs l'heritent au lieu de refaire la detection.
# En tete : l'environnement complet du projet s'il existe
# (scripts/installer_ci_local.sh). Avec lui, les tests qui demandent FastAPI,
# reportlab ou un pydantic recent tournent en local au lieu d'etre ignores, et
# un rouge se voit avant le push plutot que dans l'onglet Actions (22/10/2026).
if [ -z "${PY_CMD:-}" ]; then
    PY_CMD=""; PY_ARG=""
    racine_ci="$(cd "$(dirname "$0")/.." && pwd)"
    if [ -x "$racine_ci/.venv-ci/bin/python" ] && "$racine_ci/.venv-ci/bin/python" -c "import fastapi" >/dev/null 2>&1; then
        PY_CMD="$racine_ci/.venv-ci/bin/python"
    elif python3 -c "import sys" >/dev/null 2>&1; then
        PY_CMD=python3
    elif python -c "import sys" >/dev/null 2>&1; then
        PY_CMD=python
    elif py -3 -c "import sys" >/dev/null 2>&1; then
        PY_CMD=py; PY_ARG=-3
    fi
fi
PY_ARG=${PY_ARG:-}
export PY_CMD PY_ARG

# UTF-8 partout. Sous Windows, Python prend l'encodage de la console (cp1252)
# pour stdout ET pour open() sans encoding explicite. Resultat le 21/09/2026 :
# une vingtaine de tests « KO » sur un UnicodeEncodeError en imprimant une
# fleche, et deux autres rouges parce qu'ils relisaient des sources UTF-8 en
# cp1252 et n'y retrouvaient plus leur compte. Aucun n'etait un vrai echec.
# PYTHONUTF8 aligne le poste sur la CI GitHub, qui tourne en UTF-8.
export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8

# Parallelisme. En serie, la suite prenait plus de deux minutes a chaque push
# sur staging (10/09/2026 : « c'est un peu trop long ») — le genre de delai qui
# fait sortir `--no-verify`. Les tests sont independants (base :memory: ou
# fichier temporaire propre a chacun) : on les lance par paquets, et on affiche
# les resultats dans l'ordre alphabetique, comme avant.
# `getconf` existe sur macOS et Linux ; `nproc` seulement sur Linux.
JOBS=${CI_JOBS:-$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 4)}
[ "$JOBS" -gt 8 ] 2>/dev/null && JOBS=8
[ "$JOBS" -lt 1 ] 2>/dev/null && JOBS=1

# `timeout` est un outil GNU : il n'existe pas sur macOS (sauf coreutils via
# Homebrew, sous le nom `gtimeout`). Sans ce repli, chaque test sortait en 127
# « command not found » et TOUS s'affichaient KO sur le Mac (10/09/2026), ce qui
# ressemble a une catastrophe et n'est qu'un outil absent. perl est livre avec
# macOS : `alarm` survit a `exec` et tue le test au bout du delai.
avec_delai() {
    delai=$1; shift
    if command -v timeout >/dev/null 2>&1; then
        timeout -k 5 "$delai" "$@"
    elif command -v gtimeout >/dev/null 2>&1; then
        gtimeout -k 5 "$delai" "$@"
    else
        perl -e 'alarm shift @ARGV; exec @ARGV or exit 127' "$delai" "$@"
    fi
}

# Travailleur : `ci_local.sh --un <test> <dossier>` joue UN test et depose sa
# sortie et son code dans le dossier. Appele par xargs -P plus bas.
# `</dev/null` : sans lui, un test qui lit stdin attend au clavier et bloque
# indefiniment en local. Pas de $( ) autour du test : la substitution attend la
# fermeture du tube, et un test qui laisse un enfant derriere lui bloquait la
# boucle meme apres le timeout (test_mystock_declinaisons, 27/08/2026).
if [ "${1:-}" = "--un" ]; then
    t=$2; dossier=$3; nom=$(basename "$t")
    # 300 s par test : seul, le plus long prend une vingtaine de secondes, mais
    # huit en parallele sur un portable (chacun rejoue ~200 migrations) en
    # faisaient depasser deux de 120 s (22/10/2026) — faux rouge.
    avec_delai "${CI_DELAI_TEST:-300}" $PY_CMD $PY_ARG "$t" </dev/null >"$dossier/$nom.log" 2>&1
    echo $? >"$dossier/$nom.code"
    exit 0
fi
# Syntaxe JS : node si present. Sinon, sur macOS, JavaScriptCore via
# osascript (livre avec le systeme) : sans ce repli, le Mac sans Node marquait
# TOUS les fichiers KO et le push partait en --no-verify, ce qui coupait aussi
# les tests. Aucun des deux : on ignore, GitHub juge.
if [ "${1:-}" = "--js" ]; then
    if command -v node >/dev/null 2>&1; then
        node --check "$2" >/dev/null 2>&1 || echo "  KO  $2"
    elif command -v osascript >/dev/null 2>&1; then
        r=$(osascript -l JavaScript -e 'function run(a){var s=$.NSString.stringWithContentsOfFileEncodingError(a[0],4,null);if(!s)return "KO";try{new Function(s.js);return "ok"}catch(e){return "KO "+e}}' "$2" 2>&1)
        case "$r" in ok) ;; *) echo "  KO  $2 — $r" ;; esac
    fi
    exit 0
fi

echec=0
titre() { printf '\n\033[1m== %s\033[0m\n' "$1"; }

titre "Syntaxe Python"
if [ -z "$PY_CMD" ]; then
    echo "  ignore (aucun Python utilisable sur ce poste)"
elif $PY_CMD $PY_ARG -m compileall -q -j 0 app config.py main.py database.py tests scripts tools; then
    echo "  ok"
else
    echo "  KO"; echec=1
fi

titre "Syntaxe JavaScript"
js_ko=$(find static app -name '*.js' -not -path '*/node_modules/*' -not -name '*.min.js' -print0 \
    | xargs -0 -n 1 -P "$JOBS" bash "$SELF" --js)
n=$(printf '%s' "$js_ko" | grep -c 'KO' || true)
[ -n "$js_ko" ] && printf '%s\n' "$js_ko"
if [[ $n -eq 0 ]]; then echo "  ok  ($(find static app -name '*.js' -not -path '*/node_modules/*' -not -name '*.min.js' | wc -l | tr -d ' ') fichiers)"; else echec=1; fi

titre "Marqueurs de conflit"
if git --no-optional-locks grep -nE '^(<<<<<<<|>>>>>>>|\|\|\|\|\|\|\|)' -- '*.py' '*.js' '*.css' >/dev/null 2>&1; then
    git --no-optional-locks grep -nE '^(<<<<<<<|>>>>>>>|\|\|\|\|\|\|\|)' -- '*.py' '*.js' '*.css'
    echo "  KO"; echec=1
else
    echo "  ok"
fi

titre "Tests"
if [ -z "$PY_CMD" ]; then
    echo "  ignore (aucun Python utilisable — GitHub reste le juge)"
    printf '\n'
    if [[ $echec -ne 0 ]]; then echo "CI LOCALE : ECHEC"; exit 1; fi
    echo "CI LOCALE : VERT (etapes Python non jouees)"
    exit 0
fi
# En local, FastAPI n'est pas toujours installe dans le python courant. Un test
# qui ne peut pas importer ses dependances n'est pas un test rouge : le signaler
# comme tel ferait ignorer les vrais echecs.
if [ -n "$PY_CMD" ] && $PY_CMD $PY_ARG -c "import fastapi" 2>/dev/null; then DEPS=1; else DEPS=0
    echo "  (FastAPI absent de ce python : les tests qui en dependent sont ignores)"
fi
QUARANTAINE=$(grep -oE '^test_[a-z0-9_]+\.py' tests/CI_QUARANTAINE.txt 2>/dev/null || true)
if [ -n "$QUARANTAINE" ]; then
    echo "  en quarantaine (tests/CI_QUARANTAINE.txt) :"
    echo "$QUARANTAINE" | sed 's/^/    - /'
fi
# Un dossier temporaire propre a ce lancement : un chemin fixe dans /tmp
# appartient au premier utilisateur qui l'a cree, et les lancements suivants
# sous un autre compte echouaient en "Permission denied" sur TOUS les tests.
# Le paquet manquant figure-t-il dans requirements.txt ? (nom du module de
# premier niveau, compare sans casse, tirets et soulignes confondus ; les
# quelques paquets dont le module porte un autre nom sont listes a la main).
module_requis() {
    local mod
    mod=$(printf '%s' "$1" | sed -n "s/.*No module named '\([A-Za-z0-9_]*\).*/\1/p" | head -1)
    [[ -z "$mod" ]] && return 0
    case "$mod" in
        PIL) mod=pillow ;; yaml) mod=pyyaml ;; dateutil) mod=python-dateutil ;;
        multipart) mod=python-multipart ;; jose) mod=python-jose ;; dotenv) mod=python-dotenv ;;
        fitz) mod=pymupdf ;; docx) mod=python-docx ;; pptx) mod=python-pptx ;; bs4) mod=beautifulsoup4 ;;
    esac
    mod=$(printf '%s' "$mod" | tr 'A-Z_' 'a-z-')
    sed 's/[<>=!~;[ ].*//' requirements.txt | tr 'A-Z_' 'a-z-' | grep -qx "$mod"
}

DOSSIER=$(mktemp -d "${TMPDIR:-/tmp}/mysifa_ci.XXXXXX")
trap 'rm -rf "$DOSSIER"' EXIT
debut=$(date +%s)
# Base deja migree, construite UNE fois puis copiee par chaque test qui part
# d'une base vide (app/core/database.py, _partir_de_la_base_ci). Sans elle,
# chacun rejouait les ~300 migrations : 6,7 s contre 1 s par test, l'essentiel
# des trois minutes (07/12/2026). Si la construction echoue, on n'exporte rien
# et chaque test migre sa base comme avant : l'erreur sortira dans les tests.
# Affectations en tete et pas `env` : avec_delai est une fonction du script.
if MYSIFA_CI_BASE_MIGREE= DB_PATH="$DOSSIER/base_migree.db" ERP_MIRROR_DB="$DOSSIER/base_migree_erp.db" \
       avec_delai 300 $PY_CMD $PY_ARG -c "import database" </dev/null >"$DOSSIER/base_migree.log" 2>&1; then
    export MYSIFA_CI_BASE_MIGREE="$DOSSIER/base_migree.db"
    echo "  base migree construite en $(( $(date +%s) - debut )) s"
else
    echo "  (base migree non construite : chaque test migre sa propre base)"
fi
for t in tests/test_*.py; do
    nom=$(basename "$t")
    if echo "$QUARANTAINE" | grep -qx "$nom"; then continue; fi
    printf '%s\n' "$t"
done | xargs -I{} -P "$JOBS" bash "$SELF" --un {} "$DOSSIER" 2>/dev/null || true

for t in tests/test_*.py; do
    nom=$(basename "$t")
    if echo "$QUARANTAINE" | grep -qx "$nom"; then continue; fi
    printf '  %-42s ' "$nom"
    code=$(cat "$DOSSIER/$nom.code" 2>/dev/null || echo 127)
    sortie=$(cat "$DOSSIER/$nom.log" 2>/dev/null)
    if [[ $code -eq 0 ]]; then
        echo "ok"
    elif [[ "$sortie" == *"No module named"* ]] \
         && [[ ! "$sortie" =~ No\ module\ named\ \'(app|database|config|tools|scripts)([.\']) ]] \
         && module_requis "$sortie"; then
        # Paquet tiers pas installe sur ce poste : la CI GitHub, elle, installe
        # requirements.txt et reste juge. Un module DU PROJET introuvable reste
        # un echec : c'est en general un renommage a moitie fait. Un paquet
        # ABSENT de requirements.txt aussi (module_requis) : GitHub ne l'a pas
        # non plus — le 26/11/2026, un test ecrit pour pytest passait ici pour
        # « ignore » et cassait la CI de staging.
        echo "ignore (dependance absente de ce poste)"
    elif [[ "$sortie" == *"No such file or directory: 'node'"* ]] && ! command -v node >/dev/null 2>&1; then
        # Test qui execute du JavaScript avec Node : la CI GitHub l'a, le Mac
        # non. Meme regle qu'un paquet tiers absent.
        echo "ignore (Node absent de ce poste)"
    elif [[ $code -eq 142 || $code -eq 124 || $code -eq 137 ]]; then
        echo "KO (trop long : arrete apres ${CI_DELAI_TEST:-300} s)"; echec=1
    else
        echo "KO"; echec=1
        # Les dernieres lignes du test : sans elles, un KO local oblige a
        # relancer le test a la main juste pour savoir de quoi il s'agit.
        tail -n 4 "$DOSSIER/$nom.log" 2>/dev/null | sed 's/^/      | /'
    fi
done
echo "  ($(( $(date +%s) - debut )) s, $JOBS en parallele)"

printf '\n'
if [[ $echec -ne 0 ]]; then echo "CI LOCALE : ECHEC"; exit 1; fi
echo "CI LOCALE : TOUT EST VERT"
