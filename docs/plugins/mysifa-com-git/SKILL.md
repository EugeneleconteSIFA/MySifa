---
name: mysifa-com-git
description: Génère la commande d'Eugène pour envoyer sa branche feature vers `staging`, dans le dépôt où se trouve son terminal (MySifa comme mysifa_com). macOS/zsh ou Windows/PowerShell. Utilise ce skill dès qu'Eugène demande de « préparer la commande git », « push staging », « envoyer sur staging », « merger sur staging », « je veux merger mes changements », ou toute variante impliquant de propager du code vers staging. Ce skill ENVOIE et commite ; pour RÉCUPÉRER depuis GitHub, c'est `mysifa-gitpull`. Trigger même si Eugène ne dit ni « skill » ni « mysifa-com-git ».
---

# Envoyer une branche feature vers staging

Version source de ce skill : `docs/plugins/mysifa-com-git/SKILL.md` dans le dépôt
MySifa. La copie installée dans le plugin claude.ai doit être remplacée par
celle-ci à chaque modification.

## Ce que fait la commande

Tout le travail est dans `scripts/pousser_staging.sh` (dépôt MySifa) :

1. affiche le dépôt, la branche et les changements, refuse si on n'est pas
   sur `feature/*` ou `feat/*` ;
2. commite tout (`git add .`) et pousse la branche feature ;
3. fusionne avec `origin/staging` **sans changer de branche** (`git merge-tree`) :
   le dossier de travail ne bouge jamais ;
4. joue la CI locale sur le résultat exact de la fusion, dans un dossier
   temporaire ;
5. pousse sur staging. Si staging a bougé pendant les tests (autre
   conversation), la fusion est refaite et poussée sans rejouer la CI locale ;
   un vrai conflit arrête tout. L'étape finale est sous verrou : deux pushes du
   même poste passent l'un après l'autre.

**Règle absolue : jamais de `git checkout staging`.** L'ancien bloc basculait le
dossier sur staging : une autre conversation Claude ouverte sur le même dossier
voyait ses fichiers changer sous ses pieds, et le hook pre-push testait un
dossier en mouvement. C'était la cause des pushes qui « buguent » à deux.

## Message de commit

Français, minuscules, `snake_case`, 1 à 3 mots, reflète la conversation :
`valo_mp`, `ref_rse_qa`, `fix_stock`, `tarif_ceva`. Pas de `feat:`/`fix:`.
Contexte flou → `wip`, et le signaler à Eugène.

## Bloc à afficher

Une ligne au-dessus : le message. Puis le bloc, seul `<MESSAGE>` est rempli.
Jamais de nom de branche en dur : le script la lit dans le terminal.

### bash/zsh (macOS) — défaut

```bash
"$(git rev-parse --show-toplevel)/scripts/pousser_staging.sh" '<MESSAGE>'
```

### PowerShell (Windows) — si Eugène le demande ou si le contexte est Windows

Le script passe par le bash de Git for Windows.

```powershell
& "$env:ProgramFiles\Git\bin\bash.exe" "$(git rev-parse --show-toplevel)/scripts/pousser_staging.sh" '<MESSAGE>'
```

Terminer par : *« Version bash/zsh — dis « en powershell » pour l'autre. »*
(et l'inverse).

### Dépôt sans `scripts/pousser_staging.sh` (mysifa_com)

Copier le script dans ce dépôt plutôt que revenir à l'ancien bloc à
`git checkout staging`.

## Variables utiles (à ne proposer que si Eugène le demande)

- `MYSIFA_ESSAI=1` : fusionne et teste, ne commite ni ne pousse rien.
- `MYSIFA_SANS_TESTS=1` : saute la CI locale (GitHub la rejoue quand même).

## À ne pas faire

- Ne pas exécuter la commande soi-même : Eugène la lance dans son terminal.
- Pas de guillemets doubles autour du message, pas de `#` en fin de ligne
  (zsh interactif), pas de `!` (expansion d'historique zsh), pas d'`exit`.
- Pas d'options ajoutées (`--force`, `--amend`, tag) sans demande explicite.
- Pas d'explication ligne par ligne.
