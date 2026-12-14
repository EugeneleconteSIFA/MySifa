---
name: nc-affiches
description: Genere les PDF imprimables des non-conformites clients pour la production (atelier) et pour la logistique (problemes de transport) - une page par NC avec constat, cause, consignes, aides, page de garde par typologie, points d'attention et pages controles qualite. Utiliser des qu'Eugene parle de montrer les NC a la prod, de faire le point NC du mois, d'imprimer les non-conformites ou de refaire le PDF NC.
argument-hint: "[periode ou liste de NC]"
---

# PDF des non-conformités clients

Produit deux PDF A4 prêts à imprimer sur une imprimante bas de gamme, dans
`static/affiches/` :

| Fichier | Public | Pages |
|---|---|---|
| `nc-clients-<slug>.pdf` | Conducteurs et aide-conducteurs | garde · une page par NC atelier · 3 pages contrôles qualité · 2 pages blanches · points d’attention |
| `nc-transport-<slug>.pdf` | Logistique, expédition | garde · points d’attention · une page par NC transport |

Le rendu est entièrement fait par `scripts/generer.py` à partir d’un fichier
JSON. Le travail du skill, c’est la collecte et la rédaction de ce JSON. Modèle
complet et validé : `exemple/decembre-2026.json` (édition imprimée le 14/12/2026).

## 1. Collecter les NC

1. **MySifa** (connecteur MySifa, base `mysifa`) : tables `nc_dossiers`,
   `nc_suivis` (étapes), `nc_fichiers` (pièces jointes). Lancer d’abord
   `mysifa_schema` avec le filtre `nc_` : les colonnes évoluent. Retenir les NC
   non clôturées (une NC archivée = clôturée).
2. **Outlook** (connecteur Microsoft 365) : chercher les plaintes clients et
   les mails MySifa « NC <client> » pour récupérer constat, photos et échanges.
   Photos : `read_resource` avec `?as=file` sur l’URI de la pièce jointe.
   La boîte partagée commandes@ n’est pas accessible : ne pas insister.
3. **Retrouver le dossier de production.** Le numéro d’AR est le numéro d’OF.
   Un OF peut être produit dans un dossier groupé (`9932610+611+612+613`) :
   chercher dans `planning_entries.numero_of` et `production_data.no_dossier`
   avec `LIKE '%<6 premiers chiffres>%'` puis vérifier la référence produit.
   Dans `production_data`, lire machine, dates, arrêts et leurs commentaires
   (fondoir, niveau de colle, casses d’échenillage). Ne jamais deviner un
   dossier quand la référence est produite souvent : partir de l’AR.
4. Signaler à Eugène les incohérences trouvées (référence différente entre
   titre et fiche, date de NC postérieure à la création, AR qui ne correspond
   pas) sans les corriger dans la NC.

**Avant de rédiger, montrer la liste des NC retenues** (client, référence,
gravité, famille, public) et demander lesquelles garder. Eugène en retire
souvent plusieurs.

## 2. Rédiger le JSON

Champs : voir l’exemple. `public` vaut `atelier` ou `logistique` ; toute NC de
famille Transport va en `logistique`, jamais dans le PDF atelier.

**Règles de rédaction : elles viennent de ses retours, les respecter.**

- **Très peu de texte.** Constat : une phrase. Cause : une phrase, ou `null`
  (affiche « En cours d’analyse. »). Consignes : 2 ou 3, titre court + une
  ligne. Si une page paraît chargée, couper encore.
- Le constat est celui du client, en mots d’atelier. La cause s’appuie sur des
  faits (saisies MyProd, arrêts, absence de test enregistré), pas sur une
  hypothèse présentée comme sûre : « À confirmer. » quand c’est le cas.
- Consignes adressées au conducteur et à l’aide-conducteur (ou à la
  logistique), à l’infinitif, actionnables en machine.
- **Aide** (`aide`) seulement quand il faut une méthode (« comment tester le
  tack ») : 3 étapes maximum, questions d’auto-contrôle en liste (`questions`),
  pour que l’opérateur se pose lui-même la question. Reprendre le vocabulaire
  de `static/affiches/affiche-controles-qualite.html` et y renvoyer par son
  numéro de point.
- Familles : `Colle et adhérence`, `Impression et surface`,
  `Finition et conditionnement`, `Transport`. Une famille nouvelle doit avoir
  sa phrase dans `familles`.
- **Points d’attention** : 5 par public, une ligne chacun. Le troisième champ
  « Vu chez » ne cite que les clients réellement concernés, sinon vide.
- **Renvois de page** : ne jamais écrire un numéro de page en dur. Utiliser
  `{p:<cle>}` pour une NC et `{p:cq1}` `{p:cq2}` `{p:cq3}` pour les pages
  contrôles qualité (production, visuels, techniques). Le script les calcule.
- Pas de compteur « 1/13 », pas de pied de page, pas de mention « pas de
  photo », pas d’emoji.
- `meta` : `Réf. <réf> · AR <ar> · <quantité> · <machine, dates> · NC du <date>`,
  assez court pour tenir sur une ligne.

**Photos** : un dossier par clé de NC (`<photos>/<cle>/*.jpg`, 4 maximum),
légendes optionnelles dans `legendes.txt` (`1.jpg|Légende`). Un scan d’OF peut
être recadré sur la zone utile (grammage, adhésif, papier).

## 3. Générer

```bash
python3 -I .claude/skills/nc-affiches/scripts/generer.py --contenu <fichier.json> --photos <dossier photos>
```

Le JSON et les photos se rangent dans le scratchpad de la session, pas dans le
dépôt. Le script trouve Chrome (cache Playwright ou Google Chrome ; sinon
variable `CHROME`), imprime, ajoute les 3 pages de
`affiche-controles-qualite.html` et les 2 pages blanches, puis affiche pour
chaque page son titre et son taux de remplissage.

## 4. Vérifier avant d’envoyer

- Une page NC à plus de ~92 % de remplissage risque d’être coupée
  (`overflow:hidden`) : raccourcir le texte, ne pas réduire la police.
- Rendre les pages en PNG (pymupdf, 40–60 dpi) et les regarder, y compris
  converties en niveaux de gris : Critique (orange) et Majeure (foncé) doivent
  rester distincts.
- Vérifier que chaque renvoi « p. N » tombe sur la bonne page.
- Envoyer les deux PDF à Eugène. Ne rien commiter.

## Style (déjà dans `scripts/style.css`)

Style MySifa clair, accent orange, réglé pour l’impression : fond blanc,
contours gris foncé de 2 px, aucun grand aplat de couleur (les bandeaux sont
blancs avec un trait orange), texte courant à 17 pt, petites pastilles de
gravité pleines avec texte blanc. Ne pas revenir à des gris clairs : ils ne
sortent pas sur une imprimante bas de gamme.
