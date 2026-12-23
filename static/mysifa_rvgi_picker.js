/* ============================================================
   MySifa — Sélecteur de pièces RVGI  (v1.0)
   ------------------------------------------------------------
   Un seul composant pour trois besoins :

     - le PLANNING rattache un dossier de fabrication à des lignes
       de commande RVGI (« Numéro d'OF ») ;
     - MyExpé rattache un départ à des bons de livraison ;
     - MyExpé rattache un départ aux lignes de commande qu'il
       emporte (« ARC »), depuis le 15/09/2026.

   Pourquoi un composant et pas trois : c'est le même geste. On
   cherche une pièce, on coche ce qu'elle couvre, éventuellement une
   partie seulement d'une ligne, et on valide. Les différences
   tiennent en deux paramètres — `mode` (la nature de la pièce) et
   `objet` (ce à quoi on l'accroche), qui ne vont plus par paire.

   Un départ qui prend des lignes de commande ne dit PAS qu'elles
   sont produites, seulement qu'elles partent : la référence de
   dossier ne se propose donc que pour un dossier, et le serveur
   range ces rattachements à part.

   Ce que le composant garantit
   ----------------------------
   1. Il ne bloque JAMAIS. Le miroir de RVGI a jusqu'à douze heures
      de retard : une commande saisie ce matin n'y est pas encore.
      « Je ne trouve pas » est donc une réponse de premier rang, pas
      une punition — et elle laisse le dossier dans une liste à
      traiter au lieu de le perdre.
   2. Il ne devine pas une quantité. Cocher une ligne la couvre en
      entier. Saisir une quantité en couvre une partie, et le reste
      est calculé à partir de ce que d'autres dossiers ont déjà pris.
   3. Il ne fabrique pas la référence de dossier. Elle vient du
      serveur (`/api/rvgi/reference`), là où vit la règle de nommage.

   ── API ─────────────────────────────────────────────────────────
   MysRvgiPicker.ouvrir(opts) -> void

   opts :
     mode        'commande' (défaut) | 'livraison' — c'est aussi la
                 nature de pièce envoyée au serveur
     objet       'dossier' | 'depart'  — déduit du mode si absent
     objetId     id MySifa ; null = sélection sans enregistrement
     dossierId   pour le mode 'livraison' : les BL de ce dossier
                 remontent en tête, RVGI portant déjà le lien
     dossiers    pour le mode 'commande' : ids des dossiers de
                 fabrication déjà rattachés au départ. Leurs
                 commandes remontent en tête et s'affichent avant
                 toute recherche — rien n'est coché pour autant
     recherche   chaîne pré-remplie (le numéro déjà tapé)
     produit     article attendu (« 1164/0066 ») : une ligne d'un autre
                 article porte l'étiquette « autre produit ». Sert l'OF,
                 qui ne couvre qu'un produit (15/11/2026)
     unProduit   true pour l'OF : sans `produit`, c'est la première ligne
                 cochée qui le fixe ; les lignes d'un autre article sont
                 marquées aussitôt et le pied le dit en rouge (17/11/2026)
     titre       titre de la fenêtre, à la place du titre par défaut
     libelleRien libellé du bouton « Je ne trouve pas… » (« OF sans
                 commande » quand le sélecteur ouvre la création d'un OF)
     actionsExtra [{libelle, onClick}] : boutons de plus dans le pied, qui
                 ferment le sélecteur puis appellent onClick
     vues        [{libelle, compter(), monter(el, ctx)}] : autres façons de
                 partir, dans la MÊME fenêtre, choisies par une bascule en
                 tête (« Depuis le planning » à la création d'un OF,
                 26/11/2026 : une seconde fenêtre par-dessus la première
                 n'était ni lisible ni pratique). `compter()` rend une
                 promesse du nombre affiché sur la bascule ; `monter` peint
                 la vue dans `el`, une seule fois, ctx = {fermer, sousTitre}
     libelleVue  libellé de la vue commande quand `vues` est donné
     initial     lignes déjà rattachées, à re-cocher à l'ouverture.
                 SANS elles, valider après avoir coché une ligne
                 EFFACE les précédentes — l'enregistrement est un
                 remplacement, pas un ajout
     onValider   (res) => void  — res : {lignes, reference, etat}
     onFermer    () => void

   MysRvgiPicker.resume(el, objet, objetId, piece, opts)
       Peint dans `el` le résumé de ce qui est rattaché, et le tient
       à jour. Sert sous le champ du formulaire. `piece` le limite à
       une nature : sous l'ARC d'un départ, ses BL n'ont rien à
       faire. `opts.detacher` ajoute une croix sur chaque pièce (et
       « Tout détacher ») pour défaire un rattachement fait par
       erreur ; `opts.onChange(res)` est appelé après.
   ============================================================ */
(function (global) {
  'use strict';

  var CSS = [
    '.mrp-fond{position:fixed;inset:0;z-index:9000;display:flex;align-items:center;justify-content:center;',
    '  background:rgba(2,6,23,.62);padding:20px}',
    '.mrp{width:min(1080px,96vw);max-height:90vh;display:flex;flex-direction:column;',
    '  background:var(--card,#fff);color:var(--text,#111);border:1px solid var(--border,#dcdfe4);',
    '  border-radius:14px;overflow:hidden;box-shadow:0 24px 70px rgba(0,0,0,.4);',
    '  font-size:14px;line-height:1.45;font-family:inherit}',
    '.mrp-tete{display:flex;align-items:center;gap:12px;padding:14px 16px;border-bottom:1px solid var(--border,#dcdfe4)}',
    '.mrp-tete h2{margin:0;font-size:16px;font-weight:800}',
    '.mrp-tete .st{margin:2px 0 0;font-size:12px;color:var(--muted,#6b7280)}',
    '.mrp-x{margin-left:auto;border:1px solid var(--border,#dcdfe4);background:var(--bg,#f6f7f9);',
    '  color:var(--text2,#374151);border-radius:9px;width:30px;height:30px;cursor:pointer;font-size:17px;line-height:1}',
    '.mrp-x:hover{background:#ef4444;border-color:#ef4444;color:#fff}',
    '.mrp-cherche{display:flex;align-items:center;gap:10px;padding:12px 16px;border-bottom:1px solid var(--border,#dcdfe4)}',
    '.mrp-cherche input{flex:1;min-width:0;padding:9px 12px;border:1px solid var(--border,#dcdfe4);',
    '  border-radius:9px;background:var(--bg,#f6f7f9);color:inherit;font:inherit}',
    '.mrp-cherche input:focus{outline:none;border-color:var(--accent,#2563eb);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent,#2563eb) 15%,transparent)}',
    '.mrp-cherche input{height:38px;box-sizing:border-box}',
    /* « Inclure les soldées » : un interrupteur de la hauteur du champ, pas
       une case perdue au bout de la ligne (retour du 26/11/2026). */
    '.mrp-bascule{position:relative;display:inline-flex;align-items:center;gap:9px;height:38px;box-sizing:border-box;',
    '  padding:0 12px;border:1px solid var(--border,#dcdfe4);border-radius:9px;background:var(--card,#fff);',
    '  font-size:12.5px;font-weight:600;color:var(--text2,#374151);white-space:nowrap;cursor:pointer;user-select:none}',
    '.mrp-bascule:hover{border-color:var(--accent,#2563eb)}',
    '.mrp-bascule input{position:absolute;opacity:0;width:0;height:0;margin:0}',
    '.mrp-bascule .pis{position:relative;flex:0 0 auto;width:30px;height:17px;border-radius:999px;',
    '  background:var(--border,#dcdfe4);transition:background .15s}',
    ".mrp-bascule .pis::after{content:'';position:absolute;top:2px;left:2px;width:13px;height:13px;border-radius:50%;",
    '  background:#fff;box-shadow:0 1px 2px rgba(0,0,0,.25);transition:transform .15s}',
    '.mrp-bascule input:checked + .pis{background:var(--accent,#2563eb)}',
    '.mrp-bascule input:checked + .pis::after{transform:translateX(13px)}',
    '.mrp-bascule input:focus-visible + .pis{outline:2px solid var(--accent,#2563eb);outline-offset:2px}',
    '.mrp-bascule.on{border-color:var(--accent,#2563eb);color:var(--accent,#2563eb)}',
    /* Bascule entre les façons de partir (commande / planning). */
    '.mrp-vues{display:flex;gap:4px;padding:4px;margin:12px 16px 0;width:fit-content;max-width:calc(100% - 32px);box-sizing:border-box;',
    '  background:var(--bg,#f6f7f9);border:1px solid var(--border,#dcdfe4);border-radius:11px;flex-wrap:wrap}',
    '.mrp-vue-b{display:inline-flex;align-items:center;gap:8px;border:none;background:none;padding:8px 16px;border-radius:8px;',
    '  font:inherit;font-size:13px;font-weight:700;color:var(--muted,#6b7280);cursor:pointer}',
    '.mrp-vue-b:hover{color:var(--text,#111)}',
    '.mrp-vue-b.on{background:var(--card,#fff);color:var(--accent,#2563eb);box-shadow:0 1px 3px rgba(0,0,0,.12)}',
    '.mrp-vue-b .n{min-width:18px;padding:0 7px;border-radius:999px;font-size:11px;line-height:18px;text-align:center;',
    '  background:color-mix(in srgb,var(--accent,#2563eb) 14%,transparent);color:var(--accent,#2563eb)}',
    '.mrp-vue-b .n:empty{display:none}',
    '.mrp-autre{overscroll-behavior:contain}',
    '.mrp-autre{display:none;flex:1;min-height:0;overflow-y:auto;background:var(--bg,#f6f7f9);margin-top:12px;border-top:1px solid var(--border,#dcdfe4)}',
    '.mrp.vue-autre .mrp-autre{display:block}',
    '.mrp.vue-autre .mrp-cherche,.mrp.vue-autre .mrp-sel,.mrp.vue-autre .mrp-corps,',
    '.mrp.vue-autre #mrp-choix,.mrp.vue-autre #mrp-refz,.mrp.vue-autre #mrp-ok,.mrp.vue-autre #mrp-avert{display:none !important}',
    '.mrp.a-vues .mrp-cherche{margin-top:12px;border-top:1px solid var(--border,#dcdfe4)}',
    /* Même taille quelle que soit la vue : la fenêtre ne saute plus à la
       bascule (retour du 26/11/2026). Les corps prennent la place libre. */
    '.mrp.a-vues{height:min(780px,90vh)}',
    '.mrp-fond{overscroll-behavior:contain}',
    '.mrp-corps{overscroll-behavior:contain}',
    '.mrp-corps{flex:1;min-height:0;overflow-y:auto;padding:6px 0;background:var(--bg,#f6f7f9)}',
    '.mrp-msg{padding:34px 20px;text-align:center;color:var(--muted,#6b7280);font-size:13px}',
    '.mrp-piece{margin:8px 12px;border:1px solid var(--border,#dcdfe4);border-radius:11px;overflow:hidden;background:var(--card,#fff)}',
    '.mrp-piece.suggere{border-color:var(--accent,#2563eb);box-shadow:0 0 0 2px color-mix(in srgb,var(--accent,#2563eb) 10%,transparent)}',
    '.mrp-p-tete{display:flex;align-items:center;gap:10px;padding:9px 12px;background:var(--bg,#f6f7f9);',
    '  border-bottom:1px solid var(--border,#dcdfe4);cursor:pointer}',
    '.mrp-p-tete .num{font-family:ui-monospace,Menlo,Consolas,monospace;font-weight:700;font-size:13.5px;color:var(--accent,#2563eb)}',
    '.mrp-p-tete .cli{font-weight:600;font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}',
    '.mrp-p-tete .meta{margin-left:auto;font-size:11.5px;color:var(--muted,#6b7280);white-space:nowrap}',
    '.mrp-etiq{display:inline-block;padding:1px 7px;border-radius:999px;font-size:10.5px;font-weight:700;white-space:nowrap}',
    '.mrp-etiq.sug{background:color-mix(in srgb,var(--accent,#2563eb) 14%,transparent);color:var(--accent,#2563eb)}',
    '.mrp-etiq.pris{background:rgba(234,179,8,.16);color:#a16207}',
    '.mrp-etiq.plein{background:rgba(22,163,74,.14);color:#15803d}',
    /* Déjà partie : un autre départ emporte cette ligne. Ce n'est pas un
       rattachement de production, la couleur est donc la sienne. */
    '.mrp-etiq.autre{background:rgba(248,113,113,.14);color:var(--danger,#dc2626)}',
    '.mrp-etiq.frais{background:rgba(148,163,184,.2);color:var(--muted,#64748b)}',
    '.mrp-l.frais .des,.mrp-l.frais .art,.mrp-l.frais .qte{color:var(--muted,#6b7280)}',
    '.mrp-sel{display:flex;align-items:center;gap:6px;flex-wrap:wrap;padding:8px 16px;border-bottom:1px solid var(--border,#dcdfe4)}',
    '.mrp-sel{min-height:41px;box-sizing:border-box}',
    '.mrp-sel .vide{font-size:12px;color:var(--muted,#6b7280)}',
    '.mrp-sel .t{font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.5px;color:var(--muted,#6b7280);margin-right:4px}',
    '.mrp-puce{display:inline-flex;align-items:center;gap:6px;padding:3px 4px 3px 9px;border-radius:999px;font-size:12px;',
    '  background:var(--accent-bg,color-mix(in srgb,var(--accent,#2563eb) 10%,transparent));color:var(--accent,#2563eb);border:1px solid var(--accent,#2563eb)}',
    '.mrp-puce button{border:none;background:transparent;color:inherit;cursor:pointer;font-size:14px;line-height:1;padding:0 4px}',
    '.mrp-etiq.expediee{background:rgba(99,102,241,.16);color:#4338ca}',
    '.mrp-l{display:flex;align-items:center;gap:10px;padding:7px 12px;border-bottom:1px solid var(--border,#dcdfe4);font-size:12.5px}',
    '.mrp-l:last-child{border-bottom:none}',
    '.mrp-l{cursor:pointer;user-select:none}',
    '.mrp-l:hover{background:color-mix(in srgb,var(--accent,#2563eb) 7%,transparent)}',
    // Ligne prise : teinte du thème franche et filet à gauche, lisible d'un
    // coup d'œil (retour du 19/11/2026 : le bleu pâle ne se voyait pas).
    '.mrp-l.coche,.mrp-l.coche:hover{background:color-mix(in srgb,var(--accent,#2563eb) 20%,transparent);',
    '  box-shadow:inset 4px 0 0 var(--accent,#2563eb)}',
    '.mrp-l.coche .lg,.mrp-l.coche .art{color:var(--accent,#2563eb)}',
    '.mrp-l.coche .des{color:var(--text,#111827);font-weight:600}',
    '.mrp-bascule input{accent-color:var(--accent,#2563eb)}',
    // La case à cocher n'est plus montrée : la ligne entière se choisit, et sa
    // couleur dit qu'elle est prise (retour du 19/11/2026). Elle reste dans la
    // page, invisible, parce que tout le reste du sélecteur s'appuie sur elle.
    '.mrp-l{position:relative}',
    '.mrp-l input[type=checkbox]{position:absolute;opacity:0;pointer-events:none;width:1px;height:1px;margin:0}',
    '.mrp-l:focus-visible{outline:2px solid var(--accent,#2563eb);outline-offset:-2px}',
    '.mrp-l input[type=checkbox]{width:16px;height:16px;cursor:pointer;flex:0 0 auto}',
    '.mrp-l .lg{font-family:ui-monospace,Menlo,Consolas,monospace;color:var(--muted,#6b7280);flex:0 0 30px}',
    '.mrp-l .art{font-family:ui-monospace,Menlo,Consolas,monospace;font-weight:600;flex:0 0 96px}',
    '.mrp-l .des{flex:1 1 0;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--text2,#374151)}',
    '.mrp-l .qte{flex:0 0 92px;text-align:right;font-variant-numeric:tabular-nums}',
    '.mrp-l .qsai{flex:0 0 104px}',
    '.mrp-l .qsai input{width:100%;padding:4px 7px;border:1px solid var(--border,#dcdfe4);border-radius:7px;',
    '  background:var(--bg,#f6f7f9);color:inherit;font:inherit;font-size:12px;text-align:right}',
    '.mrp-l .qsai input:disabled{opacity:.4}',
    '.mrp-l .note{flex:0 0 150px;font-size:11px;color:#a16207;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}',
    // En-tête des colonnes : « tout » et « déjà pris » ne disaient pas ce
    // qu'ils étaient (retour du 17/11/2026).
    '.mrp-l.entete{background:transparent;border-bottom:1px solid var(--border,#dcdfe4);font-size:10.5px;font-weight:700;',
    '  text-transform:uppercase;letter-spacing:.4px;color:var(--muted,#6b7280);padding-top:4px;padding-bottom:4px}',
    '.mrp-l.entete .note{color:var(--muted,#6b7280);font-size:10.5px}',
    '.mrp-l.entete .case{display:none}',
    /* La machine sur laquelle l'article est censé tourner : ce que le
       planificateur regarde en premier, juste après le produit. */
    '.mrp-mac{display:inline-block;padding:1px 7px;border-radius:6px;font-size:10.5px;font-weight:700;',
    '  white-space:nowrap;background:rgba(124,58,237,.14);color:#6d28d9;',
    '  font-family:ui-monospace,Menlo,Consolas,monospace}',
    '.mrp-mac.vide{background:rgba(148,163,184,.18);color:#64748b;font-weight:600}',
    '.mrp-l .mac{flex:0 0 auto}',
    '.mrp-pied{display:flex;align-items:center;gap:12px;flex-wrap:wrap;padding:12px 16px;',
    '  border-top:1px solid var(--border,#dcdfe4);background:var(--card,#fff)}',
    '.mrp-choix{font-size:12.5px;color:var(--muted,#6b7280)}',
    '.mrp-choix b{color:var(--text,#111)}',
    '.mrp-ref{display:flex;align-items:center;gap:8px;font-size:12.5px}',
    '.mrp-ref .v{font-family:ui-monospace,Menlo,Consolas,monospace;font-weight:700;font-size:14px;',
    '  background:color-mix(in srgb,var(--accent,#2563eb) 12%,transparent);color:var(--accent,#2563eb);border-radius:7px;padding:3px 9px}',
    '.mrp-b{margin-left:auto;display:flex;gap:8px;flex-wrap:wrap}',
    '.mrp-btn{border:1px solid var(--border,#dcdfe4);background:var(--bg,#f6f7f9);color:var(--text2,#374151);',
    '  border-radius:9px;padding:8px 14px;cursor:pointer;font:inherit;font-size:13px;font-weight:600}',
    '.mrp-btn:hover{border-color:var(--accent,#2563eb);color:var(--accent,#2563eb)}',
    '.mrp-btn.pri{background:var(--accent,#2563eb);border-color:var(--accent,#2563eb);color:#fff}',
    '.mrp-btn.pri:hover{filter:brightness(1.08);color:#fff}',
    '.mrp-btn:disabled{opacity:.5;cursor:not-allowed}',
    '.mrp-btn.doux{background:none;border-color:transparent;color:var(--muted,#6b7280);text-decoration:underline}',
    '.mrp-avert{width:100%;font-size:11.5px;color:var(--muted,#6b7280);margin:0}',
    '.mrp-avert.erreur{color:var(--danger,#dc2626);font-weight:700;font-size:12.5px}',
    /* résumé sous le champ du formulaire */
    '.mrp-res{display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:11.5px;margin-top:5px}',
    '.mrp-res .p{background:color-mix(in srgb,var(--accent,#2563eb) 12%,transparent);color:var(--accent,#2563eb);border-radius:6px;',
    '  padding:2px 7px;font-family:ui-monospace,Menlo,Consolas,monospace;font-weight:600}',
    '.mrp-res .e{border-radius:999px;padding:1px 8px;font-weight:700}',
    '.mrp-res .e.lie{background:rgba(22,163,74,.14);color:#15803d}',
    '.mrp-res .e.partiel{background:rgba(234,179,8,.16);color:#a16207}',
    '.mrp-res .e.a_verifier{background:rgba(234,88,12,.14);color:#c2410c}',
    '.mrp-res .e.a_rattacher{background:rgba(148,163,184,.2);color:#475569}',
    '.mrp-res .e.hors_commande{background:rgba(148,163,184,.2);color:#475569}',
    '.mrp-res .p .x{border:none;background:none;color:inherit;cursor:pointer;font:inherit;',
    '  font-weight:700;padding:0 0 0 5px;margin:0;opacity:.6;line-height:1}',
    '.mrp-res .p .x:hover{opacity:1;color:var(--danger,#dc2626)}',
    '.mrp-res .tout{border:none;background:none;color:var(--muted,#6b7280);cursor:pointer;font:inherit;',
    '  font-size:11.5px;padding:0;text-decoration:underline}',
    '.mrp-res .tout:hover{color:var(--danger,#dc2626)}',
    '.mrp-res button:disabled{opacity:.4;cursor:wait}',
    /* Suggestions sous le champ de saisie d'origine */
    '.mrp-sug{position:fixed;z-index:9200;background:var(--card,#fff);border:1px solid var(--border,#dcdfe4);',
    '  border-radius:11px;box-shadow:0 14px 40px rgba(0,0,0,.22);overflow:hidden;max-height:340px;overflow-y:auto;',
    '  font-size:13px;line-height:1.4;font-family:inherit;color:var(--text,#111)}',
    /* Une suggestion tient sur UNE ligne : numéro, client, article, machine,
       nombre de lignes. Deux lignes par proposition faisaient une liste de
       huit commandes haute comme la moitié de l'écran. */
    '.mrp-s-l{display:flex;align-items:center;gap:10px;white-space:nowrap;',
    '  padding:9px 13px;cursor:pointer;border-top:1px solid var(--border,#dcdfe4)}',
    '.mrp-s-l:first-child{border-top:none}',
    '.mrp-s-l:hover,.mrp-s-l.vise{background:color-mix(in srgb,var(--accent,#2563eb) 9%,transparent)}',
    '.mrp-s-l .n{flex:0 0 auto;font-family:ui-monospace,Menlo,Consolas,monospace;',
    '  font-weight:700;color:var(--accent,#2563eb)}',
    '.mrp-s-l .c{flex:1 1 auto;min-width:64px;font-weight:600;overflow:hidden;text-overflow:ellipsis}',
    '.mrp-s-l .a{flex:0 0 auto;font-family:ui-monospace,Menlo,Consolas,monospace;',
    '  font-weight:700;font-size:12px;color:var(--text,#111)}',
    '.mrp-s-l .k{flex:0 0 auto;font-size:11.5px;color:var(--muted,#6b7280)}',
    '.mrp-s-l .m{flex:0 0 auto;font-size:11px;color:#a16207;background:rgba(234,179,8,.16);',
    '  border-radius:999px;padding:1px 8px;font-weight:700}',
    '.mrp-s-pied{display:flex;gap:8px;align-items:center;flex-wrap:wrap;padding:9px 13px;',
    '  background:var(--bg,#f6f7f9);border-top:1px solid var(--border,#dcdfe4);font-size:12px}',
    '.mrp-s-pied .lien{color:var(--accent,#2563eb);cursor:pointer;font-weight:600;text-decoration:underline}',
    '.mrp-manque{display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:9px 16px;font-size:13px;',
    '  color:var(--text,#111827);border-bottom:1px solid var(--border,#dcdfe4)}',
    '.mrp-msg .mrp-manque{justify-content:center;border-bottom:0;padding:5px 0}',
    '.mrp-s-vide{padding:14px 13px;color:var(--muted,#6b7280);font-size:12.5px}',
    '.mrp-introuvable{border:1px solid #f59e0b;background:rgba(245,158,11,.12);color:#b45309;',
    '  border-radius:8px;padding:6px 11px;cursor:pointer;font:inherit;font-size:12px;font-weight:700}',
    '.mrp-introuvable:hover{background:rgba(245,158,11,.2)}',
    '@media (max-width:760px){',
    '  .mrp-l .des,.mrp-l .art{display:none}',
    '  .mrp,.mrp.a-vues{max-height:100vh;height:100vh;border-radius:0}',
    '}'
  ].join('');

  function styles() {
    if (document.getElementById('mrp-css')) return;
    var s = document.createElement('style');
    s.id = 'mrp-css';
    s.textContent = CSS;
    document.head.appendChild(s);
  }

  function esc(v) {
    return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function nb(v, dec) {
    var n = Number(v);
    if (!isFinite(n)) return v == null ? '—' : esc(v);
    return n.toLocaleString('fr-FR', { maximumFractionDigits: dec == null ? 0 : dec });
  }
  async function api(url, opts) {
    var r = await fetch(url, Object.assign({ credentials: 'include' }, opts || {}));
    if (!r.ok) {
      var m = 'Erreur';
      try { var j = await r.json(); m = j.detail || j.message || m; } catch (e) {}
      throw new Error(m);
    }
    return r.json();
  }

  var ETATS = {
    lie: 'Rattaché', partiel: 'Partiel', a_verifier: 'À vérifier',
    a_rattacher: 'À rattacher', hors_commande: 'Hors commande'
  };

  // ── La fiche produit ──────────────────────────────────────────────────────
  //
  // RVGI ne connaît la machine et la laize que pour les articles qui ont une
  // fiche de fabrication — environ une ligne de commande ouverte sur trois. On
  // affiche donc « machine inconnue » plutôt que rien : l'absence de fiche est
  // une information, et la deviner serait pire que l'avouer.

  // Pas de machine dans RVGI ? On n'écrit rien. Une pastille « machine ? » sur
  // deux lignes de commande sur trois n'apprend rien à personne et occupe la
  // place de ce qui, lui, est renseigné.
  function etiqMachine(m) {
    return m
      ? '<span class="mrp-mac" title="Machine de la fiche de fabrication RVGI">' + esc(m) + '</span>'
      : '';
  }

  // Un produit n'est injecté dans le formulaire que si TOUTES les lignes
  // retenues portent le même article. Deux articles différents dans la même
  // sélection ne se moyennent pas : on préfère ne rien pré-remplir.
  function produitCommun(lignes) {
    var art = null, p = null;
    for (var i = 0; i < (lignes || []).length; i++) {
      var l = lignes[i] || {};
      var a = l.article || (l.produit && l.produit.article) || null;
      if (!a) return null;
      if (art === null) { art = a; p = l.produit || null; }
      else if (a !== art) return null;
    }
    if (!art) return null;
    var out = {};
    if (p) for (var k in p) if (Object.prototype.hasOwnProperty.call(p, k)) out[k] = p[k];
    out.article = art;
    return out;
  }

  // Ce que la fiche produit ajoute, en une ligne survolable : format, laize et
  // référence du client. Trop long pour la liste, trop utile pour le perdre.
  function detailProduit(p) {
    var b = [];
    if (p.largeur && p.hauteur) b.push(nb(p.largeur, 2) + ' × ' + nb(p.hauteur, 2) + ' mm');
    if (p.laize) b.push('laize ' + nb(p.laize) + ' mm');
    if (p.machine) b.push('machine ' + p.machine);
    if (p.ref_client) b.push('réf. client ' + p.ref_client);
    return b.join(' · ');
  }

  // Le titre dit ce qu'on accroche ET à quoi. « Rattacher à une commande »
  // suffisait tant qu'une commande ne se rattachait qu'à un dossier ; le
  // départ ayant rejoint la partie, l'écran doit lever l'ambiguïté lui-même.
  function titrePicker(mode, objet) {
    if (mode === 'livraison') return 'Rattacher à un bon de livraison';
    return objet === 'depart'
      ? 'Lignes de commande emportées par ce départ'
      : 'Rattacher à une commande RVGI';
  }

  // Pourquoi cette pièce est remontée en tête — ce n'est pas la même raison
  // d'un écran à l'autre, et « déjà lié dans RVGI » serait faux pour un départ
  // dont la commande vient de son propre dossier de fabrication.
  function libSuggere(mode, objet) {
    if (mode === 'commande' && objet === 'depart') return 'commande du départ';
    return 'déjà lié dans RVGI';
  }

  // Les ids de dossier peuvent arriver en tableau, en fonction, ou pas du tout.
  function listeDossiers(v) {
    var brut = typeof v === 'function' ? v() : v;
    if (!brut) return [];
    if (!Array.isArray(brut)) brut = [brut];
    var out = [];
    brut.forEach(function (x) {
      var n = Number(x);
      if (n > 0 && out.indexOf(n) < 0) out.push(n);
    });
    return out;
  }

  // Cette ligne est-elle déjà partie ? La question est distincte de « est-elle
  // produite » : une ligne peut partir sans dossier (stock ancien, négoce), et
  // un dossier peut l'avoir prise sans que rien n'ait encore été expédié.
  function etiqExpedition(l) {
    var e = l && l.expedition;
    var objets = (e && e.objets) || [];
    if (!objets.length) return '';
    var refs = objets.map(function (x) { return x.ref; }).filter(Boolean).join(', ');
    return '<span class="mrp-etiq expediee" title="' +
           esc(refs ? 'Départ : ' + refs : 'Déjà emportée par un départ') +
           '">partie</span>';
  }

  // Toutes les lignes de toutes les pièces sélectionnées, à plat.
  function lignesDesPieces(pieces) {
    var out = [];
    (pieces || []).forEach(function (p) {
      (p.lignes || []).forEach(function (l) { out.push(l); });
    });
    return out;
  }

  // ── Le sélecteur ──────────────────────────────────────────────────────────

  function ouvrir(opts) {
    styles();
    var o = opts || {};
    var mode = o.mode === 'livraison' ? 'livraison' : 'commande';
    var objet = o.objet || (mode === 'commande' ? 'dossier' : 'depart');
    // La référence de dossier ne se propose qu'à un dossier : un départ qui
    // coche des lignes de commande n'a pas à en porter une.
    var propose = (mode === 'commande' && objet === 'dossier');
    var dossiers = listeDossiers(o.dossiers);
    var etat = { pieces: [], choix: {}, jeton: 0, ouvertes: o.soldees ? 0 : 1, manque: [], ref: '', reliquat: false };
    var vues = (o.vues || []).filter(function (v) { return v && v.libelle && v.monter; });

    // Ce qui est déjà rattaché revient coché. L'enregistrement remplace la
    // sélection entière : sans cette reprise, ajouter une deuxième commande
    // effacerait la première, et le champ afficherait deux numéros là où la
    // base n'en porterait plus qu'un.
    (o.initial || []).forEach(function (c) {
      if (!c || !c.numero) return;
      var lg = (c.ligne === null || c.ligne === undefined || c.ligne === '') ? null : Number(c.ligne);
      etat.choix[String(c.numero) + ':' + (lg == null ? '' : lg)] = {
        numero: String(c.numero), ligne: lg,
        qte: (c.qte === null || c.qte === undefined || c.qte === '') ? null : Number(c.qte),
        confirme: true,
        vu_qte: (c.vu_qte === null || c.vu_qte === undefined) ? null : Number(c.vu_qte),
        vu_article: c.vu_article || null, vu_client: c.vu_client || null
      };
    });

    var fond = document.createElement('div');
    fond.className = 'mrp-fond';
    fond.innerHTML =
      '<div class="mrp' + (vues.length ? ' a-vues' : '') + '" role="dialog" aria-modal="true">' +
        '<div class="mrp-tete"><div><h2>' + esc(o.titre || titrePicker(mode, objet)) +
        '</h2><p class="st" id="mrp-st">—</p></div>' +
        '<button type="button" class="mrp-x" title="Fermer">×</button></div>' +
        (vues.length
          ? '<div class="mrp-vues" role="tablist">' +
              '<button type="button" class="mrp-vue-b on" role="tab" data-vue="-1">' + esc(o.libelleVue || 'Depuis une commande') + '</button>' +
              vues.map(function (v, i) {
                return '<button type="button" class="mrp-vue-b" role="tab" data-vue="' + i + '">' + esc(v.libelle) +
                  '<span class="n" data-vue-n="' + i + '"></span></button>';
              }).join('') +
            '</div>'
          : '') +
        '<div class="mrp-cherche">' +
          '<input type="search" id="mrp-q" autocomplete="off" placeholder="' +
            (mode === 'commande'
              ? 'N° de commande, client, article, désignation…'
              : 'N° de BL, n° de commande, client…') + '">' +
          (mode === 'commande'
            ? '<label class="mrp-bascule" title="Montrer aussi les commandes entièrement livrées">' +
                '<input type="checkbox" id="mrp-sold"><span class="pis"></span>Inclure les soldées</label>'
            : '') +
        '</div>' +
        // Ce qui est déjà coché reste sous les yeux, quelle que soit la
        // recherche en cours : sans ça, chercher une deuxième commande
        // cachait la première, et on ne savait plus ce qu'on avait pris.
        // Toujours affichée : apparaître au premier choix décalait la liste sous
        // la souris, et le clic suivant tombait sur la ligne voisine.
        '<div class="mrp-sel" id="mrp-sel"><span class="t">Lignes choisies</span>' +
          '<span class="vide">aucune — cliquez sur une ligne pour la prendre</span></div>' +
        '<div class="mrp-corps" id="mrp-corps"><div class="mrp-msg">Tape au moins deux caractères.</div></div>' +
        '<div class="mrp-autre" id="mrp-autre"></div>' +
        '<div class="mrp-pied">' +
          '<span class="mrp-choix" id="mrp-choix">Aucune ligne cochée</span>' +
          (propose
            ? '<span class="mrp-ref" id="mrp-refz" style="display:none">Référence proposée <span class="v" id="mrp-ref"></span></span>'
            : '') +
          '<span class="mrp-b">' +
            (o.actionsExtra || []).map(function (a, i) {
              return '<button type="button" class="mrp-btn doux" data-extra="' + i + '">' + esc(a.libelle) + '</button>';
            }).join('') +
            '<button type="button" class="mrp-btn doux" id="mrp-rien">' +
              (o.libelleRien ? esc(o.libelleRien)
                : 'Je ne trouve pas ' + (mode === 'commande' ? 'ma commande' : 'mon BL')) + '</button>' +
            '<button type="button" class="mrp-btn" id="mrp-annul">Annuler</button>' +
            '<button type="button" class="mrp-btn pri" id="mrp-ok" disabled>Valider</button>' +
          '</span>' +
          '<p class="mrp-avert" id="mrp-avert"></p>' +
        '</div>' +
      '</div>';
    document.body.appendChild(fond);
    // La page derrière ne défile plus tant que la fenêtre est ouverte
    // (retour du 26/11/2026) ; rendu à la fermeture, quelle qu'elle soit.
    var html = document.documentElement, avantDefil = html.style.overflow;
    html.style.overflow = 'hidden';
    function rendreDefilement() { html.style.overflow = avantDefil; }
    // Les pages défilent souvent dans un bloc à elles (`.main` de MyProd), que
    // l'overflow du document n'arrête pas : la molette ne fait défiler que la
    // liste de la fenêtre, et rien quand elle est en butée.
    fond.addEventListener('wheel', function (e) {
      var el = e.target;
      while (el && el !== fond) {
        var st = getComputedStyle(el).overflowY;
        if ((st === 'auto' || st === 'scroll') && el.scrollHeight > el.clientHeight + 1) {
          var bas = e.deltaY > 0;
          if (bas ? el.scrollTop + el.clientHeight < el.scrollHeight - 1 : el.scrollTop > 0) return;
          break;
        }
        el = el.parentElement;
      }
      e.preventDefault();
    }, { passive: false });
    fond.addEventListener('touchmove', function (e) {
      if (!(e.target.closest && e.target.closest('.mrp-corps,.mrp-autre'))) e.preventDefault();
    }, { passive: false });

    var $ = function (id) { return fond.querySelector('#' + id); };
    var corps = $('mrp-corps'), champ = $('mrp-q');

    function fermer() {
      fond.remove();
      rendreDefilement();
      document.removeEventListener('keydown', auClavier);
      if (o.onFermer) o.onFermer();
    }
    function auClavier(e) { if (e.key === 'Escape') { e.stopPropagation(); fermer(); } }
    document.addEventListener('keydown', auClavier);
    fond.addEventListener('click', function (e) { if (e.target === fond) fermer(); });
    fond.querySelector('.mrp-x').addEventListener('click', fermer);
    $('mrp-annul').addEventListener('click', fermer);
    Array.prototype.forEach.call(fond.querySelectorAll('[data-extra]'), function (b) {
      b.addEventListener('click', function () {
        var a = (o.actionsExtra || [])[Number(b.getAttribute('data-extra'))];
        fond.remove();
        rendreDefilement();
        document.removeEventListener('keydown', auClavier);
        if (a && a.onClick) a.onClick();
      });
    });

    // ── Autres vues (bascule en tête) ───────────────────────────────────────
    var stCommande = null, vueCourante = -1, montees = {};
    function allerVue(i) {
      if (i === vueCourante) return;
      var st = $('mrp-st');
      if (vueCourante === -1) stCommande = st.textContent;
      vueCourante = i;
      fond.querySelector('.mrp').classList.toggle('vue-autre', i >= 0);
      Array.prototype.forEach.call(fond.querySelectorAll('[data-vue]'), function (b) {
        var on = Number(b.getAttribute('data-vue')) === i;
        b.classList.toggle('on', on);
        b.setAttribute('aria-selected', on ? 'true' : 'false');
      });
      var zone = $('mrp-autre');
      Array.prototype.forEach.call(zone.children, function (c) { c.style.display = 'none'; });
      if (i < 0) {
        st.textContent = stCommande || '—';
        setTimeout(function () { champ.focus(); }, 0);
        return;
      }
      st.textContent = '';
      if (!montees[i]) {
        montees[i] = document.createElement('div');
        zone.appendChild(montees[i]);
        vues[i].monter(montees[i], {
          fermer: fermer,
          sousTitre: function (t) { if (vueCourante === i) $('mrp-st').textContent = t || ''; montees[i]._st = t; }
        });
      } else {
        st.textContent = montees[i]._st || '';
      }
      montees[i].style.display = '';
    }
    Array.prototype.forEach.call(fond.querySelectorAll('[data-vue]'), function (b) {
      b.addEventListener('click', function () { allerVue(Number(b.getAttribute('data-vue'))); });
    });
    vues.forEach(function (v, i) {
      if (!v.compter) return;
      Promise.resolve().then(v.compter).then(function (n) {
        var el = fond.querySelector('[data-vue-n="' + i + '"]');
        if (el && n != null) el.textContent = String(n);
      }, function () {});
    });

    // ── Recherche ───────────────────────────────────────────────────────────
    var minuteur = null;
    champ.addEventListener('input', function () {
      clearTimeout(minuteur);
      minuteur = setTimeout(chercher, 280);
    });
    var sold = $('mrp-sold');
    if (sold && !etat.ouvertes) { sold.checked = true; sold.parentNode.classList.add('on'); }
    if (sold) sold.addEventListener('change', function () {
      etat.ouvertes = sold.checked ? 0 : 1;
      sold.parentNode.classList.toggle('on', sold.checked);
      chercher();
    });

    async function chercher() {
      var q = champ.value.trim();
      var jeton = ++etat.jeton;
      if (q.length < 2 && !(mode === 'livraison' && o.dossierId) &&
          !(mode === 'commande' && dossiers.length)) {
        corps.innerHTML = '<div class="mrp-msg">Tape au moins deux caractères.</div>';
        return;
      }
      corps.innerHTML = '<div class="mrp-msg">Recherche dans le miroir de RVGI…</div>';
      var url = mode === 'commande'
        ? '/api/rvgi/commandes?ouvertes=' + etat.ouvertes + '&q=' + encodeURIComponent(q) +
          (dossiers.length ? '&dossiers=' + encodeURIComponent(dossiers.join(',')) : '')
        : '/api/rvgi/livraisons?q=' + encodeURIComponent(q) +
          (o.dossierId ? '&dossier_id=' + encodeURIComponent(o.dossierId) : '');
      var r;
      try { r = await api(url); }
      catch (e) {
        if (jeton !== etat.jeton) return;
        corps.innerHTML = '<div class="mrp-msg">' + esc(e.message) + '</div>';
        return;
      }
      if (jeton !== etat.jeton) return;
      etat.pieces = r.pieces || [];
      etat.manque = phrasesManque(r);
      var st = $('mrp-st');
      if (st) {
        st.textContent = r.miroir && r.miroir.releve_le
          ? 'Miroir de RVGI relevé le ' + String(r.miroir.releve_le).slice(0, 16).replace('T', ' ') +
            ' — une pièce plus récente n\'y est pas encore.'
          : 'Miroir de RVGI.';
      }
      peindre();
    }

    // ── Rendu ───────────────────────────────────────────────────────────────
    function cle(p, l) { return p.numero + ':' + (l.ligne == null ? '' : l.ligne); }

    function htmlManque() {
      return (etat.manque || []).map(function (m) {
        return '<div class="mrp-manque"><span>' + esc(m.texte) + '</span>' +
          (m.raison === 'soldee' && etat.ouvertes
            ? '<button type="button" class="mrp-btn doux" data-voir-soldees="1">Afficher les soldées</button>' : '') +
          '</div>';
      }).join('');
    }
    corps.addEventListener('click', function (ev) {
      if (!ev.target.closest('[data-voir-soldees]') || !sold) return;
      sold.checked = true;
      sold.dispatchEvent(new Event('change'));
    });

    function peindre() {
      if (!etat.pieces.length) {
        var manque = etat.manque || [];
        // Le retard du miroir n'explique que ce qu'il ne connaît pas.
        var retard = !manque.length || manque.some(function (m) { return m.raison === 'absente'; });
        corps.innerHTML = '<div class="mrp-msg">' + (htmlManque() || 'Aucune pièce ne correspond.<br>') +
          (retard
            ? '<span style="font-size:12px">Les données de RVGI ont jusqu\'à douze heures de retard : une pièce ' +
              'saisie ce matin peut ne pas y être.</span>'
            : '') + '</div>';
        majPied();
        return;
      }
      var h = htmlManque() + '<div class="mrp-l entete" aria-hidden="true">' +
        '<span class="case"></span><span class="lg">Lg</span><span class="art">Article</span>' +
        (mode === 'commande' ? '<span class="mac"></span>' : '') +
        '<span class="des">Désignation</span><span class="qte">Commandé</span>' +
        '<span class="qsai" title="Une partie seulement de la ligne : saisir la quantité. Vide = toute la ligne.">À prendre</span>' +
        '<span class="note" title="Dossiers ou OF déjà rattachés à cette ligne">Déjà sur</span></div>';
      etat.pieces.forEach(function (p, ip) {
        var sug = (p.lignes || []).some(function (l) { return l.suggere; });
        var pc = mode === 'commande' ? produitCommun(p.lignes) : null;
        h += '<div class="mrp-piece' + (sug ? ' suggere' : '') + '" data-p="' + ip + '">' +
             '<div class="mrp-p-tete" data-tout="' + ip + '" title="Cocher ou décocher toute la pièce">' +
               '<span class="num">' + esc(p.numero) + '</span>' +
               '<span class="cli">' + esc(p.client || '—') + '</span>' +
               (pc ? '<span class="mrp-etiq" style="background:rgba(148,163,184,.16);' +
                     'font-family:ui-monospace,Menlo,Consolas,monospace">' + esc(pc.article) + '</span>' +
                     etiqMachine(pc.machine) : '') +
               (sug ? '<span class="mrp-etiq sug">' + esc(libSuggere(mode, objet)) + '</span>' : '') +
               etiqEtat(p.etat) +
               (p.expediee ? '<span class="mrp-etiq expediee">déjà expédiée</span>' : '') +
               '<span class="meta">' + nb(p.nb_lignes) + ' ligne' + (p.nb_lignes > 1 ? 's' : '') +
               (p.date ? ' · ' + String(p.date).slice(0, 10).split('-').reverse().join('/') : '') +
               '</span>' +
             '</div>';
        (p.lignes || []).forEach(function (l, il) {
          var k = cle(p, l);
          var c = etat.choix[k];
          var pris = (l.rattachement && l.rattachement.objets) || [];
          // Ligne de frais (outils, cliché, port) : pas un produit, un OF ne
          // part pas de là (9912584 L2 cochée au lieu de la L1, 26/11/2026).
          var frais = o.unProduit && mode === 'commande' && l.article && !estProduit(l.article);
          h += '<div class="mrp-l' + (c ? ' coche' : '') + (frais ? ' frais' : '') + '" data-p="' + ip + '" data-l="' + il + '"' +
               ' tabindex="0" role="checkbox" aria-checked="' + (c ? 'true' : 'false') + '">' +
               '<input type="checkbox" data-coche="' + esc(k) + '"' + (c ? ' checked' : '') + '>' +
               '<span class="lg">' + (l.ligne != null ? 'L' + l.ligne : '') + '</span>' +
               '<span class="art">' + esc(l.article || (l.numcde ? 'cde ' + l.numcde : '')) + '</span>' +
               (mode === 'commande' ? '<span class="mac">' + etiqMachine(l.machine) + '</span>' : '') +
               '<span class="des">' + esc(l.des1 || '') + '</span>' +
               '<span class="qte">' + (l.qte != null ? nb(l.qte) : '—') + '</span>' +
               '<span class="qsai"><input type="number" min="0" step="1" data-qte="' + esc(k) + '"' +
                 ' title="Quantité à prendre sur cette ligne. Vide = toute la ligne."' +
                 (c ? '' : ' disabled') + ' placeholder="toute" value="' +
                 (c && c.qte != null ? esc(c.qte) : '') + '"></span>' +
               (mode === 'commande' && produitCourant() && estProduit(l.article) &&
                l.article !== produitCourant()
                 ? '<span class="mrp-etiq autre" title="Un OF ne couvre qu\'un produit : ' + esc(produitCourant()) + '">autre produit</span>'
                 : '') +
               (frais ? '<span class="mrp-etiq frais" title="Ligne de frais, pas un produit : un OF part de la ligne des étiquettes">frais</span>' : '') +
               // Nommer QUI a déjà la ligne : « déjà pris » seul ne disait ni
               // par quoi, ni si c'était un problème.
               (pris.length
                 ? '<span class="note" title="Déjà rattachée à : ' + esc(pris.map(libPris).join(', ')) + '">' +
                   esc(libPris(pris[0]) || 'déjà pris') + (pris.length > 1 ? ' +' + (pris.length - 1) : '') + '</span>'
                 : '<span class="note"></span>') +
               etiqExpedition(l) +
               '</div>';
        });
        h += '</div>';
      });
      corps.innerHTML = h;

      corps.querySelectorAll('[data-coche]').forEach(function (el) {
        el.addEventListener('change', function () { basculer(el.getAttribute('data-coche'), el.checked); });
      });
      // Toute la ligne se coche, pas seulement le petit carré (retour du
      // 19/11/2026). La quantité à prendre garde son propre clic.
      corps.querySelectorAll('.mrp-l').forEach(function (row) {
        function basculerLigne() {
          var cb = row.querySelector('[data-coche]');
          if (!cb || cb.disabled) return;
          cb.checked = !cb.checked;
          cb.dispatchEvent(new Event('change', { bubbles: true }));
        }
        row.addEventListener('click', function (ev) {
          if (ev.target.closest('input:not([data-coche]), button, a, select, textarea')) return;
          basculerLigne();
        });
        // Au clavier : Espace ou Entrée sur la ligne.
        row.addEventListener('keydown', function (ev) {
          if (ev.target !== row || (ev.key !== ' ' && ev.key !== 'Enter')) return;
          ev.preventDefault();
          basculerLigne();
        });
      });
      corps.querySelectorAll('[data-qte]').forEach(function (el) {
        el.addEventListener('input', function () {
          var c = etat.choix[el.getAttribute('data-qte')];
          if (!c) return;
          var v = el.value.trim();
          c.qte = v === '' ? null : Number(v.replace(',', '.'));
          majPied();
        });
      });
      corps.querySelectorAll('[data-tout]').forEach(function (el) {
        el.addEventListener('click', function (ev) {
          if (ev.target.tagName === 'INPUT') return;
          toutePiece(Number(el.getAttribute('data-tout')));
        });
      });
      majPied();
    }

    // « OF 9932856/L2 », « Dossier 9932856 - L1 » : la nature d'abord.
    function libPris(x) {
      var nature = x.objet === 'of' ? 'OF ' : (x.objet === 'dossier' ? 'Dossier ' : (x.objet === 'depart' ? 'Départ ' : ''));
      return nature + (x.ref || '');
    }

    function etiqEtat(e) {
      if (e === 'rattache') return '<span class="mrp-etiq plein">déjà rattachée</span>';
      if (e === 'partiel') return '<span class="mrp-etiq pris">partiellement prise</span>';
      return '';
    }

    function trouver(k) {
      for (var i = 0; i < etat.pieces.length; i++) {
        var p = etat.pieces[i];
        for (var j = 0; j < (p.lignes || []).length; j++) {
          if (cle(p, p.lignes[j]) === k) return { p: p, l: p.lignes[j] };
        }
      }
      return null;
    }

    // Les lignes RVGI derrière ce qui est coché. Une pièce cochée en entier
    // n'a qu'une seule clé mais couvre toutes ses lignes : c'est bien
    // l'ensemble de ses articles qu'il faut regarder pour dire s'il n'y en a
    // qu'un.
    function lignesChoisies() {
      var out = [];
      Object.keys(etat.choix).forEach(function (k) {
        var c = etat.choix[k];
        if (c.ligne == null) {
          for (var i = 0; i < etat.pieces.length; i++) {
            if (String(etat.pieces[i].numero) === String(c.numero)) {
              out = out.concat(etat.pieces[i].lignes || []);
              return;
            }
          }
          return;
        }
        var t = trouver(k);
        if (t) out.push(t.l);
      });
      return out;
    }

    function basculer(k, coche) {
      if (!coche) { delete etat.choix[k]; }
      else {
        var t = trouver(k);
        if (!t) return;
        etat.choix[k] = {
          numero: String(t.p.numero), ligne: t.l.ligne == null ? null : Number(t.l.ligne),
          qte: null, confirme: true,
          vu_qte: t.l.qte == null ? null : Number(t.l.qte),
          vu_article: t.l.article || null, vu_client: t.p.client || null
        };
      }
      var q = corps.querySelector('[data-qte="' + CSS_escape(k) + '"]');
      if (q) { q.disabled = !coche; if (!coche) q.value = ''; }
      var cb = corps.querySelector('[data-coche="' + CSS_escape(k) + '"]');
      var ligneEl = cb && cb.closest('.mrp-l');
      if (ligneEl) {
        ligneEl.classList.toggle('coche', !!coche);
        ligneEl.setAttribute('aria-checked', coche ? 'true' : 'false');
      }
      // Le produit de l'OF peut venir de changer (première ligne cochée) :
      // on remarque les lignes tout de suite, sans perdre la position.
      if (o.unProduit && !o.produit) {
        var haut = corps.scrollTop;
        peindre();
        corps.scrollTop = haut;
        return;
      }
      majPied();
    }

    function estProduit(a) { return !!a && /^\d+\/\d+$/.test(String(a)); }

    // Le produit de l'OF : celui de la fiche s'il est connu, sinon l'article
    // de la première ligne de produit cochée.
    function produitCourant() {
      if (o.produit) return o.produit;
      if (!o.unProduit) return null;
      var ks = Object.keys(etat.choix);
      for (var i = 0; i < ks.length; i++) {
        var c = etat.choix[ks[i]];
        if (estProduit(c.vu_article)) return c.vu_article;
      }
      var ls = lignesChoisies();
      for (var j = 0; j < ls.length; j++) if (estProduit(ls[j].article)) return ls[j].article;
      return null;
    }

    // Les articles de produit couverts par la sélection (frais exclus).
    function articlesChoisis() {
      var vus = {};
      Object.keys(etat.choix).forEach(function (k) {
        var c = etat.choix[k];
        if (estProduit(c.vu_article)) vus[c.vu_article] = 1;
      });
      lignesChoisies().forEach(function (l) { if (estProduit(l.article)) vus[l.article] = 1; });
      return Object.keys(vus).sort();
    }

    // Une pièce entière ne s'enregistre PAS ligne par ligne : un seul
    // rattachement au document. Une commande de 84 lignes ferait sinon
    // 84 enregistrements pour une seule intention.
    function toutePiece(ip) {
      var p = etat.pieces[ip];
      if (!p) return;
      var kTout = p.numero + ':';
      var deja = !!etat.choix[kTout];
      (p.lignes || []).forEach(function (l) { delete etat.choix[cle(p, l)]; });
      if (deja) delete etat.choix[kTout];
      else etat.choix[kTout] = {
        numero: String(p.numero), ligne: null, qte: null, confirme: true,
        vu_client: p.client || null
      };
      peindre();
    }

    function CSS_escape(s) { return String(s).replace(/"/g, '\\"'); }

    var minuteurRef = null;
    function majSelection() {
      var z = $('mrp-sel');
      if (!z) return;
      var cles = Object.keys(etat.choix);
      if (!cles.length) {
        z.innerHTML = '<span class="t">Lignes choisies</span>' +
          '<span class="vide">aucune — cliquez sur une ligne pour la prendre</span>';
        return;
      }
      z.innerHTML = '<span class="t">Lignes choisies</span>' + cles.map(function (k) {
        var c = etat.choix[k];
        var lib = c.numero + (c.ligne == null ? ' (entière)' : ' L' + c.ligne) +
          (c.vu_article ? ' · ' + c.vu_article : '') +
          (c.qte != null ? ' · ' + nb(c.qte) : (c.vu_qte != null && c.ligne != null ? ' · ' + nb(c.vu_qte) : ''));
        return '<span class="mrp-puce">' + esc(lib) +
          '<button type="button" data-retirer="' + esc(k) + '" title="Retirer">×</button></span>';
      }).join('');
      z.querySelectorAll('[data-retirer]').forEach(function (b) {
        b.addEventListener('click', function () {
          var k = b.getAttribute('data-retirer');
          delete etat.choix[k];
          if (etat.pieces.length) peindre(); else majPied();
        });
      });
    }

    function majPied() {
      majSelection();
      var n = Object.keys(etat.choix).length;
      $('mrp-choix').innerHTML = n
        ? '<b>' + n + '</b> ligne' + (n > 1 ? 's' : '') + ' cochée' + (n > 1 ? 's' : '')
        : 'Aucune ligne cochée';
      $('mrp-ok').disabled = !n;
      var avert = $('mrp-avert');
      var partiel = Object.keys(etat.choix).some(function (k) { return etat.choix[k].qte != null; });
      var arts = o.unProduit ? articlesChoisis() : [];
      var autres = o.produit ? arts.filter(function (a) { return a !== o.produit; }) : [];
      avert.classList.toggle('erreur', arts.length > 1 || autres.length > 0);
      if (arts.length > 1) {
        avert.textContent = arts.length + ' produits différents cochés (' + arts.join(', ') +
          ') : un OF ne couvre qu\'un produit. Faites un OF par produit — ou validez quand même pour des modèles imprimés ensemble (un motif sera demandé).';
      } else if (autres.length) {
        avert.textContent = 'La ligne cochée (' + autres.join(', ') + ') n\'est pas le produit de la fiche (' + o.produit + ').';
      } else {
        avert.textContent = partiel
          ? 'Une quantité saisie ne couvre qu\'une partie de la ligne. Laisser vide couvre tout ce qui reste.'
          : '';
      }
      if (!propose) return;
      clearTimeout(minuteurRef);
      minuteurRef = setTimeout(majReference, 220);
    }

    async function majReference() {
      var z = $('mrp-refz');
      var cles = Object.keys(etat.choix);
      if (!cles.length) { z.style.display = 'none'; return; }
      var lignes = cles.map(function (k) {
        var c = etat.choix[k];
        return c.numero + ':' + (c.ligne == null ? '' : c.ligne);
      }).join(',');
      try {
        var r = await api('/api/rvgi/reference?lignes=' + encodeURIComponent(lignes) +
                          (o.objetId && objet === 'dossier' ? '&dossier_id=' + o.objetId : ''));
        etat.ref = r.reference; etat.reliquat = r.reliquat;
        $('mrp-ref').textContent = r.reference || '—';
        z.style.display = r.reference ? 'flex' : 'none';
      } catch (e) { z.style.display = 'none'; }
    }

    // ── Validation ──────────────────────────────────────────────────────────
    $('mrp-ok').addEventListener('click', function () { valider(null); });
    $('mrp-rien').addEventListener('click', function () { valider('a_rattacher'); });

    async function valider(force) {
      var lignes = force ? [] : Object.keys(etat.choix).map(function (k) { return etat.choix[k]; });
      var res = { lignes: lignes, reference: force ? '' : etat.ref, etat: force || null,
                  piece: mode,
                  produit: force || mode !== 'commande' ? null : produitCommun(lignesChoisies()) };
      if (o.objetId) {
        var b = $('mrp-ok'); b.disabled = true;
        try {
          var r = await api('/api/rvgi/rattachements', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ objet: objet, objet_id: o.objetId, piece: mode,
                                   lignes: lignes, etat: force })
          });
          res.etat = r.etat; res.texte = r.texte; res.rattachements = r.rattachements;
        } catch (e) {
          b.disabled = false;
          $('mrp-avert').textContent = 'Enregistrement refusé : ' + e.message;
          return;
        }
      }
      fermer();
      if (o.onValider) o.onValider(res);
    }

    // Ouverture : on lance la recherche si on a déjà de quoi
    majPied();
    if (o.recherche) champ.value = o.recherche;
    setTimeout(function () { champ.focus(); champ.select(); }, 30);
    if ((o.recherche && o.recherche.trim().length >= 2) ||
        (mode === 'livraison' && o.dossierId) ||
        (mode === 'commande' && dossiers.length)) {
      chercher();
    }
  }

  /* Pourquoi une commande tapée n'apparaît pas : le serveur donne la raison,
     l'écran la dit (23/12/2026). Avant, « Aucune pièce ne correspond » accusait
     toujours le retard du miroir, alors que la commande était soldée. */
  function phrasesManque(r) {
    var par = {};
    ((r && r.introuvables) || []).forEach(function (x) { (par[x.raison] = par[x.raison] || []).push(x.numero); });
    var dire = {
      soldee: ['est soldée dans RVGI.', 'sont soldées dans RVGI.'],
      supprimee: ['a été supprimée dans RVGI.', 'ont été supprimées dans RVGI.'],
      sans_ligne: ['n\'a aucune ligne dans RVGI.', 'n\'ont aucune ligne dans RVGI.'],
      absente: ['n\'est pas dans les données reçues de RVGI.', 'ne sont pas dans les données reçues de RVGI.']
    };
    var out = Object.keys(dire).filter(function (k) { return par[k]; }).map(function (k) {
      var n = par[k];
      return { raison: k, texte: (n.length > 1 ? 'Les commandes ' + n.slice(0, -1).join(', ') + ' et ' + n[n.length - 1]
                                               : 'La commande ' + n[0]) + ' ' + dire[k][n.length > 1 ? 1 : 0] };
    });
    if (r && r.soldees) out.push({ raison: 'soldee', texte: 'Seules des commandes soldées correspondent.' });
    return out;
  }

  // ── Résumé sous un champ de formulaire ────────────────────────────────────

  async function resume(el, objet, objetId, piece, opts) {
    if (!el) return;
    styles();
    var o = opts || {};
    if (!objetId) { el.innerHTML = ''; return; }
    var rows;
    try {
      var r = await api('/api/rvgi/rattachements/' + encodeURIComponent(objet) + '/' +
                        encodeURIComponent(objetId) +
                        (piece ? '?piece=' + encodeURIComponent(piece) : ''));
      rows = r.rattachements || [];
      var e = r.etat || 'a_rattacher';
      var h = '<span class="e ' + esc(e) + '">' + esc(ETATS[e] || e) + '</span>';
      rows.slice(0, 8).forEach(function (x, i) {
        var lib = esc(x.numero) + (x.ligne != null ? '/L' + x.ligne : '');
        h += '<span class="p">' + lib + (x.qte != null ? ' · ' + nb(x.qte) : '') +
             (o.detacher
               ? '<button type="button" class="x" data-detacher="' + i + '" title="Détacher ' +
                 lib + '" aria-label="Détacher ' + lib + '">×</button>'
               : '') +
             '</span>';
      });
      if (rows.length > 8) {
        h += '<span>+ ' + (rows.length - 8) + '</span>';
      }
      if (o.detacher && rows.length > 1) {
        h += '<button type="button" class="tout" data-detacher="tout">Tout détacher</button>';
      }
      if (!rows.length) {
        h += '<span>' + (piece === 'commande' && objet === 'depart'
          ? 'aucune ligne de commande rattachée'
          : 'aucune pièce RVGI rattachée') + '</span>';
      }
      el.className = 'mrp-res';
      el.innerHTML = h;
    } catch (err) { el.innerHTML = ''; return; }

    if (!o.detacher) return;
    el.querySelectorAll('[data-detacher]').forEach(function (b) {
      b.addEventListener('click', function (ev) {
        ev.preventDefault(); ev.stopPropagation();
        var cle = b.getAttribute('data-detacher');
        detacher(cle === 'tout' ? null : rows[Number(cle)]);
      });
    });

    // L'enregistrement est un remplacement : on renvoie tout ce qui reste,
    // tel que lu, en retirant la pièce visée (ou tout, pour « Tout détacher »).
    async function detacher(cible) {
      var lib = cible ? cible.numero + (cible.ligne != null ? '/L' + cible.ligne : '') : '';
      var nom = objet === 'depart' ? 'ce départ' : (objet === 'of' ? 'cet OF' : 'ce dossier');
      var q = cible
        ? 'Détacher ' + lib + ' de ' + nom + ' ?'
        : 'Détacher toutes les pièces RVGI de ' + nom + ' ?';
      var oui = typeof global.mysifaConfirm === 'function'
        ? await global.mysifaConfirm({ title: 'Détacher la commande', message: q, confirmLabel: 'Détacher' })
        : confirm(q);
      if (!oui) return;
      var restes = cible ? rows.filter(function (x) { return x !== cible; }) : [];
      var lignes = restes.map(function (x) {
        return { numero: String(x.numero), ligne: x.ligne == null ? null : Number(x.ligne),
                 qte: x.qte == null ? null : Number(x.qte), confirme: x.etat === 'confirme',
                 vu_qte: x.vu_qte == null ? null : Number(x.vu_qte),
                 vu_article: x.vu_article || null, vu_client: x.vu_client || null,
                 note: x.note || null };
      });
      el.querySelectorAll('button').forEach(function (x) { x.disabled = true; });
      var res;
      try {
        res = await api('/api/rvgi/rattachements', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ objet: objet, objet_id: Number(objetId),
                                 piece: piece || null, lignes: lignes, etat: null })
        });
      } catch (err) {
        el.querySelectorAll('button').forEach(function (x) { x.disabled = false; });
        if (o.onErreur) o.onErreur(err); else alert(err.message);
        return;
      }
      await resume(el, objet, objetId, piece, o);
      if (o.onChange) o.onChange({ etat: res.etat, texte: res.texte, lignes: lignes,
                                   detache: cible ? lib : 'tout' });
    }
  }

  // ── Le champ de saisie EST le lien vers RVGI ─────────────────────────────
  //
  // On ne met pas un bouton à côté d'un champ libre : on cherche dans RVGI
  // pendant que l'utilisateur tape le numéro qu'il aurait tapé de toute façon.
  // Le bouton « introuvable » n'apparaît que lorsqu'il sert — quand la
  // recherche n'a rien rendu — parce qu'il n'y a rien à proposer d'autre.

  function attacher(input, opts) {
    styles();
    var o = opts || {};
    var mode = o.mode === 'livraison' ? 'livraison' : 'commande';
    var objet = o.objet || (mode === 'commande' ? 'dossier' : 'depart');
    var boite = null, minuteur = null, jeton = 0, pieces = [], vise = -1;

    function objetId() { return o.objetId ? (typeof o.objetId === 'function' ? o.objetId() : o.objetId) : null; }
    function dossierId() { return typeof o.dossierId === 'function' ? o.dossierId() : o.dossierId; }
    // Relue à chaque frappe : sur un départ en cours de saisie, la liste des
    // dossiers change pendant que le formulaire est ouvert.
    function dossiers() { return listeDossiers(o.dossiers); }

    // Un champ qui porte plusieurs numéros (« 9938763 + 9938764 ») se cherche
    // sur le DERNIER saisi : chercher la chaîne entière ne trouve jamais rien,
    // et c'est précisément quand on ajoute une deuxième pièce qu'on a besoin
    // de la liste. Les champs à valeur unique — le numéro d'OF d'un dossier,
    // qui peut légitimement s'écrire « 9932128+129 » — gardent leur valeur
    // telle quelle.
    function texteRecherche() {
      var v = input.value.trim();
      if (o.remplir !== false) return v;
      var bouts = v.split(/[\s+,;]+/).filter(Boolean);
      return bouts.length ? bouts[bouts.length - 1] : '';
    }

    function fermer() {
      if (boite) { boite.remove(); boite = null; }
      vise = -1;
      document.removeEventListener('scroll', placer, true);
      window.removeEventListener('resize', placer);
    }
    function placer() {
      if (!boite) return;
      var r = input.getBoundingClientRect();
      // La liste est plus large que le champ : une suggestion porte cinq
      // informations sur une ligne, et à 340 px le nom du client se réduisait
      // à « SO… ». On déborde vers la droite, sans sortir de la fenêtre.
      var large = Math.min(Math.max(560, r.width), window.innerWidth - 16);
      boite.style.left = Math.max(8, Math.min(r.left, window.innerWidth - large - 8)) + 'px';
      boite.style.top = (r.bottom + 4) + 'px';
      boite.style.width = large + 'px';
    }
    function ouvrirBoite(html) {
      if (!boite) {
        boite = document.createElement('div');
        boite.className = 'mrp-sug';
        document.body.appendChild(boite);
        document.addEventListener('scroll', placer, true);
        window.addEventListener('resize', placer);
      }
      boite.innerHTML = html;
      placer();
    }

    async function chercher() {
      var q = texteRecherche();
      var j = ++jeton;
      if (q.length < 2) { fermer(); return; }
      ouvrirBoite('<div class="mrp-s-vide">Recherche dans RVGI…</div>');
      var ids = dossiers();
      var url = mode === 'commande'
        ? '/api/rvgi/commandes?ouvertes=1&limite=8&q=' + encodeURIComponent(q) +
          (ids.length ? '&dossiers=' + encodeURIComponent(ids.join(',')) : '')
        : '/api/rvgi/livraisons?limite=8&q=' + encodeURIComponent(q) +
          (dossierId() ? '&dossier_id=' + encodeURIComponent(dossierId()) : '');
      var r;
      try { r = await api(url); }
      catch (e) {
        if (j !== jeton) return;
        ouvrirBoite('<div class="mrp-s-vide">' + esc(e.message) + '</div>');
        return;
      }
      if (j !== jeton) return;
      pieces = r.pieces || [];
      peindre(r);
    }

    function peindre(r) {
      var h = '';
      var manque = phrasesManque(r);
      var soldee = manque.some(function (m) { return m.raison === 'soldee'; });
      pieces.forEach(function (p, i) {
        var pris = p.etat === 'rattache' ? 'déjà rattachée'
                 : (p.etat === 'partiel' ? 'partiellement prise' : '');
        // Le produit et sa machine, systématiquement : c'est ce qui permet de
        // reconnaître la bonne commande sans l'ouvrir. Plusieurs articles dans
        // la même commande → on le dit, on n'en choisit pas un au hasard.
        var pc = mode === 'commande' ? produitCommun(p.lignes) : null;
        // Tout sur une seule ligne, dans l'ordre où on reconnaît une commande :
        // le numéro, le client, l'article, la machine. Le libellé du produit est
        // laissé de côté — il est long, il est déjà dans la désignation de
        // l'article, et il repousse la machine hors de vue.
        var prod = '';
        if (mode === 'commande') {
          prod = pc
            ? '<span class="a" title="' + esc(detailProduit(pc)) + '">' + esc(pc.article) + '</span>' +
              etiqMachine(pc.machine)
            : '<span class="k">' + esc(p.nb_lignes) + ' articles</span>';
        }
        h += '<div class="mrp-s-l" data-i="' + i + '">' +
             '<span class="n">' + esc(p.numero) + '</span>' +
             '<span class="c">' + esc(p.client || '—') + '</span>' +
             prod +
             '<span class="k">' + esc(p.nb_lignes) + ' ligne' + (p.nb_lignes > 1 ? 's' : '') + '</span>' +
             (pris ? '<span class="m">' + pris + '</span>' : '') +
             '</div>';
      });
      if (!pieces.length) {
        h += '<div class="mrp-s-vide">' +
             (manque.map(function (m) { return esc(m.texte); }).join('<br>') ||
              'Aucun' + (mode === 'commande' ? 'e commande' : ' BL') + ' ne correspond dans les données de RVGI.') + '<br>' +
             ((!manque.length || manque.some(function (m) { return m.raison === 'absente'; })) && r && r.miroir && r.miroir.releve_le
               ? 'Relevé le ' + String(r.miroir.releve_le).slice(0, 16).replace('T', ' ') +
                 ' — une pièce saisie depuis n\'y est pas.'
               : '') + '</div>';
      }
      h += '<div class="mrp-s-pied">' +
           (pieces.length || soldee || (mode === 'commande' && dossiers().length)
             ? '<span class="lien" data-lignes="1">' +
               (soldee && !pieces.length ? 'Afficher les soldées…' : 'Choisir des lignes précises…') + '</span>'
             : '') +
           '<button type="button" class="mrp-introuvable" data-introuvable="1">' +
           (mode === 'commande' ? 'Commande introuvable' : 'BL introuvable') + '</button>' +
           '</div>';
      ouvrirBoite(h);

      boite.querySelectorAll('[data-i]').forEach(function (el) {
        el.addEventListener('mousedown', function (ev) {
          ev.preventDefault();
          prendre(pieces[Number(el.getAttribute('data-i'))]);
        });
      });
      var lien = boite.querySelector('[data-lignes]');
      if (lien) lien.addEventListener('mousedown', function (ev) {
        ev.preventDefault(); fermer(); ouvrirComplet(soldee && !pieces.length);
      });
      var intr = boite.querySelector('[data-introuvable]');
      if (intr) intr.addEventListener('mousedown', function (ev) {
        ev.preventDefault(); marquerIntrouvable();
      });
    }

    // Ce qui est déjà rattaché, pour ne pas l'effacer en ajoutant une pièce.
    function initial() {
      var v = typeof o.initial === 'function' ? o.initial() : o.initial;
      return Array.isArray(v) ? v : [];
    }

    // Choisir une pièce dans la liste la rattache EN ENTIER — c'est le cas
    // courant. Le détail ligne par ligne reste à un clic, sous la liste.
    //
    // Elle s'AJOUTE à ce qui est déjà rattaché : un départ porte couramment
    // deux BL et trois commandes, tapés l'un après l'autre. Comme
    // l'enregistrement est un remplacement, la requête repart avec l'ensemble,
    // et une pièce déjà présente n'est pas doublée.
    async function prendre(p) {
      if (!p) return;
      fermer();
      var lignes = initial().map(function (c) {
        return { numero: String(c.numero),
                 ligne: (c.ligne === null || c.ligne === undefined || c.ligne === '') ? null : Number(c.ligne),
                 qte: (c.qte === null || c.qte === undefined || c.qte === '') ? null : Number(c.qte),
                 confirme: true, vu_qte: c.vu_qte == null ? null : Number(c.vu_qte),
                 vu_article: c.vu_article || null, vu_client: c.vu_client || null };
      });
      if (!lignes.some(function (l) { return String(l.numero) === String(p.numero); })) {
        lignes.push({ numero: String(p.numero), ligne: null, qte: null, confirme: true,
                      vu_client: p.client || null });
      }
      await poser(lignes, null, String(p.numero),
                  mode === 'commande' ? produitCommun(p.lignes) : null,
                  p.client || null);
    }

    async function marquerIntrouvable() {
      fermer();
      await poser([], 'a_rattacher', null, null, null);
    }

    async function poser(lignes, force, texte, produit, client) {
      var id = objetId();
      if (id) {
        try {
          var r = await api('/api/rvgi/rattachements', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ objet: objet, objet_id: Number(id), piece: mode,
                                   lignes: lignes, etat: force })
          });
          if (o.onChange) o.onChange({ etat: r.etat, texte: r.texte, lignes: lignes,
                                       piece: mode, enregistre: true,
                                       produit: produit || null,
                                       client: client || null });
        } catch (e) {
          if (o.onErreur) o.onErreur(e); else alert(e.message);
          return;
        }
      } else if (o.onChange) {
        o.onChange({ etat: force || (lignes.length ? 'lie' : 'a_rattacher'),
                     texte: texte, lignes: lignes, piece: mode, enregistre: false,
                     produit: produit || null, client: client || null });
      }
      if (texte && o.remplir !== false) input.value = texte;
    }

    function ouvrirComplet(soldees) {
      ouvrir({
        soldees: soldees === true,
        mode: mode, objet: objet, objetId: objetId(), dossierId: dossierId(),
        dossiers: dossiers(), initial: initial(),
        recherche: texteRecherche(),
        onValider: function (res) {
          if (res.reference && o.remplir !== false && !input.value.trim()) input.value = res.reference;
          if (o.onChange) o.onChange({ etat: res.etat, texte: res.texte, lignes: res.lignes,
                                       piece: mode,
                                       enregistre: !!objetId(), reference: res.reference,
                                       produit: res.produit || null,
                                       client: (res.lignes && res.lignes.length
                                                ? res.lignes[0].vu_client : null) || null });
        }
      });
    }

    input.setAttribute('autocomplete', 'off');
    input.addEventListener('input', function () {
      clearTimeout(minuteur);
      minuteur = setTimeout(chercher, 300);
    });
    input.addEventListener('focus', function () { if (texteRecherche().length >= 2) chercher(); });
    input.addEventListener('blur', function () { setTimeout(fermer, 160); });
    input.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') { fermer(); return; }
      if (!boite) return;
      var els = boite.querySelectorAll('[data-i]');
      if (!els.length) return;
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        vise = e.key === 'ArrowDown' ? Math.min(els.length - 1, vise + 1) : Math.max(0, vise - 1);
        els.forEach(function (x) { x.classList.remove('vise'); });
        els[vise].classList.add('vise');
        els[vise].scrollIntoView({ block: 'nearest' });
      } else if (e.key === 'Enter' && vise >= 0) {
        e.preventDefault();
        prendre(pieces[vise]);
      }
    });
    return { ouvrirComplet: ouvrirComplet, fermer: fermer };
  }

  global.MysRvgiPicker = { ouvrir: ouvrir, attacher: attacher, resume: resume, ETATS: ETATS };
})(window);
