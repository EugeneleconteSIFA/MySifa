"""Reception RVGI -> stock MyStock : lire, apparier, convertir.

Une ligne de reception de l'ERP doit devenir un mouvement de stock. Entre les
deux il y a trois traductions, et chacune s'est deja revelee piegeuse.

## L'article : un TRIPLET, pas un couple

`mat_mat` porte plusieurs lignes pour un meme `(code1, code2)`, une par type :
`1183/0001` est une glassine en type 2 et un velin en type 3. Le type de la
LIGNE D'ACHAT dit laquelle est la bonne. Tout ce module raisonne donc sur
`(code1, code2, type)`.

Les types au-dessus de 100 (802, 807, 817...) sont des variantes de fiche : ils
ne decrivent pas ce qu'on achete et n'entrent jamais dans la cle.

## La quantite : des METRES LINEAIRES, quoi que dise `cua`

Sur les bobines, `cdf_ligne.cua` vaut `10` ou `M²`, tous deux « metre carre »
dans `fic_ua`. C'est faux pour la quantite : `cua` decrit l'unite de PRIX.
Verifie en croisant `lif_ligne.qte` avec `stm_hist`, qui ecrit la meme valeur :
`552/0007` recoit 20 000 pour des bobines que `mat_mat.libt2` annonce a
« 10.000 ml », soit deux bobines ; `552/0005` recoit 64 009 pour des bobines de
« 16.000 ml », soit quatre. Diviser par la laize -- le reflexe naturel devant un
`cua` en metres carres -- donnerait un metrage faux d'un facteur deux.

## L'unite de gestion : celle du magasin, pas celle du fournisseur

MyStock tient les bobines en BOBINES, les adhesifs en KILOS, les cartons et les
mandrins en PALETTES. Le meme raisonnement que le destockage de fin de dossier
(`besoins_matieres._quantite_a_destocker`), en sens inverse. Une quantite qu'on
ne sait pas convertir n'est pas approximee : la ligne reste a integrer et dit ce
qui lui manque.

## Deux regimes d'entree

Personne ne scanne un carton : il entre directement. Une bobine, si -- et c'est
ce scan qui relie plus tard la bobine consommee en production a son certificat
FSC, par `stock_reception_items.code_barre`.

Jusqu'au 10/09/2026 une bobine creait une reception EN ATTENTE et le stock ne
bougeait qu'au scan. Verification faite ce jour-la, ce chemin ne menait nulle
part : le scan cree son propre lot (`LOT-AAAAMMJJ-HH-...`) et ne rejoint jamais
la reception RVGI, restee a zero bobine ; et l'import de packing list, depuis le
09/09, n'ecrit volontairement aucun stock « parce que la reception RVGI
l'alimente ». Une bobine recue par packing list n'entrait donc jamais en stock.

Regle depuis le 10/09 : la reception RVGI est la SEULE entree de stock, bobines
comprises. La reception MyStock rattachee reste creee -- c'est elle qui porte
le lien ERP -- et le scan comme la packing list ne font plus que de la
tracabilite. `regime` distingue encore les deux familles pour l'affichage.
"""

import re
import unicodedata

from config import unites_comptage

# ── Ce que MyStock sait recevoir ────────────────────────────────────────────
#
# type RVGI -> (categorie MyStock, sous-section si elle discrimine, regime)
#
# Le regime « attente » est celui des bobines : elles passent par le scan du
# magasin. « direct » entre en stock des l'integration.
PERIMETRE = {
    3:  ("complexe", None,           "attente"),
    4:  ("glassine", None,           "attente"),
    5:  ("frontal",  "Velin",        "attente"),
    6:  ("frontal",  "Couché",       "attente"),
    7:  ("frontal",  "Thermiques",   "attente"),
    8:  ("frontal",  "Synthétique",  "attente"),
    9:  ("adhesif",  None,           "direct"),
    15: ("mandrin",  None,           "direct"),
    19: ("carton",   None,           "direct"),
    20: ("palette",  None,           "direct"),
}

# Types d'achat qui melangent matieres suivies et consommables. « Emballage »
# (16) porte les intercalaires et les conteneurs -- references carton de
# MyStock -- mais aussi le film etirable, le ruban adhesif, les pochettes, que
# personne ne suit en stock. Tout prendre remplirait la file de lignes a jamais
# inappariables ; ne rien prendre faisait disparaitre la reception
# d'intercalaires du 17/09/2026 (LGP, cde 6041), livree avec les cartons.
#
# Une ligne de ces types entre donc dans la file a une condition : son article
# est deja apparie, ou son libelle designe nettement une reference MyStock de
# la categorie (score >= SEUIL_SOUS_CONDITION). Le seuil est pose sur les
# donnees du 28/09/2026 : intercalaire 0,75, conteneur 1,00 ; film etirable,
# corniere, coiffe, pochettes restent a 0,50 ou moins.
PERIMETRE_SOUS_CONDITION = {
    16: ("carton", None, "direct"),
    # Boites (fonds, couvercles, F&C) : la reprise d'inventaire du 01/10/2026
    # en a apparie neuf a des references MyStock. Elles entrent dans la file
    # quand leur article est apparie, comme l'emballage -- pas toutes d'office.
    18: ("carton", None, "direct"),
}
SEUIL_SOUS_CONDITION = 0.6

# Une proposition n'est PRESELECTIONNEE dans la liste qu'au-dessus de ce
# seuil ; en dessous, elle reste proposee mais la liste s'ouvre sur
# « choisir ». Cas du 09/12/2026 : « Couche avec barriere alu adhesif special
# pneu » (1225/0001, aucune reference MyStock encore) s'ouvrait sur « Couche
# adhesif congelation » a 50 % -- le seul mot « couche » en commun. Un
# appariement preselectionne se valide d'un clic, et un appariement faux ne se
# voit qu'a l'inventaire suivant.
SEUIL_PRESELECTION = 0.6


def perimetre_de(type_code):
    """(categorie, sous-section, regime) d'un type d'achat, ou None."""
    t = int(type_code)
    return PERIMETRE.get(t) or PERIMETRE_SOUS_CONDITION.get(t)


# Unite de gestion du stock, par categorie. Doit rester aligne sur
# `stock._mp_unite_gestion` : deux reponses differentes pour la meme matiere
# rendraient le stock incomparable a lui-meme.
UNITE_GESTION = {
    "complexe": "bobine", "glassine": "bobine", "frontal": "bobine",
    "adhesif": "kg", "carton": "palette", "mandrin": "palette",
    "palette": "palette",
}


# ── Rapprochement par mots metier ───────────────────────────────────────────
#
# RVGI et MyStock parlent la meme langue -- « Couche Adhesif enlevable » d'un
# cote, « Couché adhésif enlevable » de l'autre -- mais pas toujours avec les
# memes mots : le fournisseur ecrit « vellum » ou « thermal », l'atelier ecrit
# « velin » et « thermique ». Une similarite de chaine brute se fait piéger par
# les accents et par les suffixes fournisseur (`H400`, `S692N-BG40WH`). On
# compare donc des ENSEMBLES de mots ramenes a une forme canonique.
SYNONYMES = {
    "vellum": "velin", "velins": "velin",
    "thermal": "thermique", "thermiques": "thermique", "therm": "thermique",
    "coated": "couche", "couches": "couche", "couché": "couche",
    "glassines": "glassine", "siliconne": "silicone", "siliconee": "silicone",
    "siliconnee": "silicone", "siliconees": "silicone", "siliconnees": "silicone",
    "silicone": "silicone", "silicones": "silicone", "release": "silicone",
    "adhesifs": "adhesif", "adh": "adhesif", "adhesive": "adhesif",
    "permanents": "permanent", "perm": "permanent",
    "removable": "enlevable", "enlevables": "enlevable",
    "freezer": "congelation", "congelation": "congelation",
    "tyre": "pneu", "tire": "pneu",
    "white": "blanc", "blanche": "blanc", "yellow": "jaune",
    "silver": "argente", "matt": "mat", "mate": "mat",
    "transparent": "transparent", "clear": "transparent",
    "acrylic": "acrylique", "hotmelt": "hotmelt",
    "core": "mandrin", "tube": "mandrin", "tubes": "mandrin",
    "roll": "bobine", "bobines": "bobine",
    "carton": "carton", "cartons": "carton", "boite": "boite",
    "pallet": "palette", "palettes": "palette",
}

# Mots qui ne discriminent rien : presents partout, ils gonflent le score sans
# rien dire. « adhesif » est dans quinze references sur dix-sept.
VIDES = frozenset({
    "de", "du", "des", "la", "le", "les", "et", "en", "pour", "par", "a", "au",
    "aux", "avec", "sur", "mm", "gsm", "g", "gr", "um", "micron", "microns",
    "ml", "m", "kg", "the", "of", "and", "for", "with", "bobine", "adhesif",
})

# Un grammage ou une epaisseur separe deux references que tout le reste
# rapproche : « PP blanc mat 120 » et « PP blanc mat 200 ». Il vaut donc autant
# qu'un mot, et son absence ne punit que lorsque les deux cotes chiffrent --
# voir `score`, ou cette dissymetrie est expliquee.
POIDS_NOMBRE = 1.0

# Les natures de support ne se confondent pas. Un PP n'est pas un PET, un PE
# n'est pas un couche -- et pourtant « PP blanc mat adhesif permanent » et
# « PET blanc adhesif permanent » partagent tout le reste. Sans cette regle, le
# rapprochement sortait le PET en tete avec 0,67 et l'aurait fait valider d'un
# clic. Quand les deux libelles declarent une nature et qu'elles ne se
# recoupent pas, le candidat est ecarte, pas seulement mal note.
NATURES = {
    "pp": "pp", "bopp": "pp", "opp": "pp",
    "pet": "pet",
    "pe": "pe", "pead": "pe", "pebd": "pe",
    "pvc": "pvc",
    "velin": "velin", "couche": "couche", "thermique": "thermique",
    "glassine": "glassine",
}


def _sans_accent(s):
    return unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()


def _decouper(texte):
    """Normalise un libelle avant tout decoupage.

    Deux details qui font echouer un rapprochement juste : les grammages colles
    a leur unite (« 60g », « 60gsm », « 95µ ») ne se ressemblent pas alors
    qu'ils disent le meme nombre, et les cotes ecrites « 385x385x208 » ne se
    separent pas toutes seules.
    """
    t = _sans_accent(texte).lower()
    t = re.sub(r"(\d)\s*[x×]\s*(\d)", r"\1 x \2", t)
    t = re.sub(r"(\d)\s*(?:gsm|g/m2|gm2|g|gr|um|u|mic|microns?|mm)\b", r"\1 ", t)
    return re.sub(r"[^a-z0-9]+", " ", t)


def mots(texte):
    """Les mots significatifs d'un libelle, ramenes a leur forme canonique."""
    out = set()
    for m in _decouper(texte).split():
        if m in VIDES or len(m) < 2 or m.isdigit():
            continue
        out.add(SYNONYMES.get(m, m))
    return out


def _nombres(texte):
    """Grammages, epaisseurs, cotes -- ce qui separe deux voisines."""
    return set(re.findall(r"\b\d{2,4}\b", _decouper(texte)))


def natures(texte):
    """Les natures de support declarees par un libelle."""
    return {NATURES[m] for m in mots(texte) if m in NATURES}


def score(texte_rvgi, texte_mysifa):
    """Proximite de deux libelles, entre 0 et 1.

    Rapportee aux mots de la reference MyStock, pas a l'union : le libelle RVGI
    porte des references fournisseur (`S692N-BG40WH`) qui n'ont pas d'equivalent
    et qui, dans une union, ecraseraient un rapprochement pourtant juste.

    Zero des que les deux libelles annoncent des natures de support qui ne se
    recoupent pas : ce n'est pas une nuance de score, c'est une autre matiere.
    """
    a, b = mots(texte_rvgi), mots(texte_mysifa)
    na, nb = _nombres(texte_rvgi), _nombres(texte_mysifa)
    # Une reference faite de ses seules cotes (« 385 x 385 x 208 mm ») n'a
    # aucun mot une fois « x » et « mm » ecartes : ses nombres sont alors tout
    # ce qui la designe. Rendre 0 faute de mots, comme avant le 28/09/2026,
    # empechait tout carton de retrouver sa reception -- la ligne RVGI
    # « Carton 385 x 385 x 208 mm » ne se voyait proposer que l'intercalaire,
    # seul carton MySifa a porter un mot.
    if not b and not nb:
        return 0.0
    na_sup, nb_sup = natures(texte_rvgi), natures(texte_mysifa)
    if na_sup and nb_sup and not (na_sup & nb_sup):
        return 0.0
    # Les nombres de la reference MyStock ne comptent au denominateur QUE si le
    # libelle RVGI en porte lui-meme. Sans cette condition, `2030` -- une
    # reference d'adhesif qui EST un nombre -- serait puni face a « Adhesif
    # congelation », qui n'a aucune raison de le citer. Avec, une reference
    # pauvre comme « 62gsm Vellum » cesse de matcher n'importe quel velin a
    # 100 % : son grammage compte contre elle quand il ne se retrouve pas.
    denom = len(b) + (len(nb) if na else 0)
    communs = len(a & b) + POIDS_NOMBRE * len(na & nb)
    return communs / denom if denom else 0.0


def proposer(libelle_rvgi, matieres, limite=4):
    """Les meilleures matieres candidates, la plus proche en tete.

    `matieres` est deja restreint a la categorie du type RVGI : on ne propose
    jamais un carton pour une bobine. Rien n'est jamais enregistre ici --
    l'appariement se decide d'un clic, parce qu'un appariement faux ne se voit
    qu'a l'inventaire suivant.
    """
    notes = []
    for m in matieres:
        s = score(libelle_rvgi, "%s %s" % (m.get("reference") or "", m.get("designation") or ""))
        if s > 0:
            notes.append((s, m))
    notes.sort(key=lambda t: (-t[0], (t[1].get("reference") or "")))
    return [{"matiere_id": m["id"], "reference": m.get("reference"),
             "designation": m.get("designation"), "score": round(s, 3)}
            for s, m in notes[:limite]]


def details_matieres(conn):
    """Ce qui distingue deux matieres voisines dans une liste de choix.

    La reference MySifa est un libelle COMMERCIAL : « PP blanc brillant 100 µm »
    ne dit ni la colle, ni le fournisseur, ni la laize. Pour apparier un article
    RVGI, il faut le libelle TECHNIQUE des variantes fournisseur et les laizes
    deja connues de la matiere.
    """
    # Seule la variante PRINCIPALE nomme la matiere dans la liste. Les joindre
    # toutes mettait en tete le libelle d'un fournisseur secondaire des que
    # celui du principal ne citait pas son nom : changer le principal sur la
    # fiche (16/10/2026, tube Ø 76 passe chez JOYE) laissait la liste
    # afficher ALLPACK. Le fournisseur est lu sur sa fiche, pas dans le texte.
    techs, fourn, laizes, vues = {}, {}, {}, set()
    try:
        for r in conn.execute(
                "SELECT v.matiere_id, v.libelle_technique, f.nom AS fournisseur "
                "FROM mp_variantes v LEFT JOIN fournisseurs_fsc f ON f.id = v.fournisseur_id "
                "WHERE v.actif = 1 ORDER BY v.principal DESC, v.id"):
            mid = int(r["matiere_id"])
            if mid in vues:
                continue
            vues.add(mid)
            if (r["libelle_technique"] or "").strip():
                techs[mid] = [r["libelle_technique"].strip()]
            if (r["fournisseur"] or "").strip():
                fourn[mid] = r["fournisseur"].strip()
    except Exception:
        pass  # table mp_variantes absente : migration pas encore passee
    try:
        for r in conn.execute(
                "SELECT ml.matiere_id, lz.valeur_mm FROM mp_matiere_laizes ml "
                "JOIN mp_laizes lz ON lz.id = ml.laize_id "
                "WHERE COALESCE(lz.actif, 1) = 1 ORDER BY lz.valeur_mm"):
            if r["valeur_mm"]:
                laizes.setdefault(int(r["matiere_id"]), []).append(float(r["valeur_mm"]))
    except Exception:
        pass
    return {mid: {"libelles_techniques": techs.get(mid, []), "laizes_mm": laizes.get(mid, []),
                  "fournisseur_principal": fourn.get(mid)}
            for mid in set(techs) | set(fourn) | set(laizes)}


def _habiller(choix, details):
    vide = {"libelles_techniques": [], "laizes_mm": [], "fournisseur_principal": None}
    for c in choix:
        c.update(details.get(c["matiere_id"], vide))
    return choix


# ── Longueur de bobine annoncee par l'ERP ───────────────────────────────────

_RE_ML = re.compile(
    r"(?:bobine|roll|rouleau|r)\D{0,12}?(\d{1,3}(?:[ .]\d{3})+|\d{3,6})\s*(?:ml|m\b|meters?|metres?)",
    re.I)


def metrage_bobine_erp(libt2):
    """Metres par bobine, lus dans `mat_mat.libt2`.

    L'ERP l'ecrit en clair et de facon remarquablement reguliere : « Ø 76 mm,
    Bobine 16.000 ml, CSO », « Roll 18 000 ml », « Roll lenght 2.000 meters ».
    Sert de repli quand MyStock ne renseigne pas son propre metrage -- cinq
    references portent encore 0 -- et de controle quand les deux existent.
    """
    if not libt2:
        return None
    m = _RE_ML.search(str(libt2))
    if not m:
        return None
    try:
        v = float(m.group(1).replace(" ", "").replace(".", ""))
    except ValueError:
        return None
    return v if v > 0 else None


# ── Conversion vers l'unite de gestion ──────────────────────────────────────

def convertir(type_rvgi, qte_rvgi, matiere, libt2=None, ml_variante=None):
    """Traduit une quantite de reception dans l'unite du magasin.

    Renvoie { quantite, unite, detail, manque[] }. Une quantite non convertible
    rend `quantite = None` et dit pourquoi : on prefere une ligne qui reste a
    integrer a un stock faux que personne ne remet en cause.
    """
    cat = (matiere.get("categorie") or "").strip().lower()
    unite = UNITE_GESTION.get(cat, "palette")
    q = None
    try:
        q = float(qte_rvgi)
    except (TypeError, ValueError):
        q = None
    if q is None or q <= 0:
        return {"quantite": None, "unite": unite, "detail": None, "alerte": None,
                "manque": ["Quantité absente ou nulle sur la ligne de réception"]}

    if unite == "kg":
        # L'adhesif s'achete et se stocke au kilo : rien a traduire.
        return {"quantite": round(q, 4), "unite": "kg", "detail": None,
                "alerte": None, "manque": []}

    if unite == "bobine":
        # `qte` est en METRES LINEAIRES malgre un `cua` en metres carres.
        #
        # C'est le conditionnement de l'ARTICLE qui fait foi, pas la fiche
        # matiere : une meme reference MyStock est achetee chez plusieurs
        # fournisseurs, qui ne livrent pas la meme longueur de bobine.
        # `70g Eco Thermal` porte 12 000 m dans MyStock ; l'article `574/0001`
        # arrive en bobines de 8 150 m et l'article `1183/0004` en 12 000.
        # Verifie sur `stm_hist` le 04/09/2026 : sur 1183/0004, les receptions
        # de 143 900, 168 180, 120 300 et 72 180 m tombent exactement sur 12,
        # 14, 10 et 6 bobines de 12 000. Le metrage MyStock, lui, ne peut pas
        # etre juste pour les deux fournisseurs a la fois.
        # Repli quand le libelle ERP ne dit pas la longueur : celle de la
        # VARIANTE fournisseur (fiche fournisseur de la matiere, mp_variantes),
        # puis seulement la longueur standard de la fiche.
        ml_var = _f(ml_variante)
        ml_ms = ml_var or _f(matiere.get("metres_lineaires_par_bobine"))
        ml_erp = metrage_bobine_erp(libt2)
        ml, origine = ((ml_erp, "conditionnement ERP") if ml_erp else
                       (ml_ms, "fiche fournisseur" if ml_var else "MyStock"))
        if not ml:
            return {"quantite": None, "unite": "bobine", "detail": None, "alerte": None,
                    "manque": ["Mètres linéaires par bobine inconnus — "
                               "ni sur la matière MyStock, ni dans le libellé RVGI"]}

        # Les deux sources se contredisent : on retient l'ERP et on le dit.
        # Sur `552/0005`, MyStock annonce 18 100 m quand l'ERP ecrit « Bobine
        # 16.000 ml », et c'est l'ERP qui tombe juste -- 64 009 m font
        # exactement 4 bobines. Entrer 3,54 bobines la ou il y en a 4 ne se
        # rattrape qu'a l'inventaire. Le message n'est donc pas une hesitation,
        # c'est une invitation a corriger la fiche matiere.
        alerte = None
        if ml_ms and ml_erp and abs(ml_ms - ml_erp) / max(ml_ms, ml_erp) > 0.02:
            alerte = ("Conditionnement retenu : %s m/bobine (ERP). "
                      "La fiche MyStock dit %s m — %s bobines au lieu de %s."
                      % (_n(ml_erp), _n(ml_ms), round(q / ml_erp, 2), round(q / ml_ms, 2)))
        return {"quantite": round(q / ml, 4), "unite": "bobine",
                "detail": "%s m ÷ %s m/bobine (%s)" % (_n(q), _n(ml), origine),
                "alerte": alerte, "manque": []}

    if unite == "palette":
        if cat == "palette":
            # Une palette reste une palette : la quantite EST deja l'unite.
            return {"quantite": round(q, 4), "unite": "palette", "detail": None,
                    "alerte": None, "manque": []}
        if int(matiere.get("stock_a_l_unite") or 0):
            # Bagues, cartons achetes au lot : RVGI compte deja des unites
            # (175 cartons x 2,016 EUR = 352,80 EUR sur la commande 5962), et
            # le stock est tenu dans cette unite. Rien a convertir.
            choix = unites_comptage(cat)
            u = (matiere.get("unite_comptage") or "").strip()
            return {"quantite": round(q, 4),
                    "unite": u if u in choix else (choix[0] if choix else "unité"),
                    "detail": None, "alerte": None, "manque": []}
        upp = _f(matiere.get("unites_par_palette"))
        if not upp:
            return {"quantite": None, "unite": "palette", "detail": None, "alerte": None,
                    "manque": ["Unités par palette non renseignées sur la matière"]}
        return {"quantite": round(q / upp, 4), "unite": "palette",
                "detail": "%s ÷ %s par palette" % (_n(q), _n(upp)),
                "alerte": None, "manque": []}

    return {"quantite": round(q, 4), "unite": unite, "detail": None,
            "alerte": None, "manque": []}


def _f(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f else None


def _n(v):
    """Un nombre lisible : « 18 100 », pas « 18100 » ni « 18,100 »."""
    if v is None:
        return "?"
    f = float(v)
    if abs(f) >= 1000:
        return f"{f:,.0f}".replace(",", "\u202f")
    return "%g" % f


# ── Lecture : ce qu'il y a a integrer ───────────────────────────────────────

CLE_DEPUIS = "reception_rvgi_depuis"

# Les lignes de reception, jointes a leur ligne de commande (l'article n'est pas
# sur `lif_ligne`) et a la fiche matiere de l'ERP (le metrage de bobine). La
# jointure vers `mat_mat` porte le TYPE : sans lui elle ramene une fiche au
# hasard parmi celles qui partagent le couple.
_SQL_LIGNES = """
    SELECT l.id AS lif_id, l.numero, l.ligne, l.amjl, l.qte, l.ref AS ref_br,
           e.rs AS fournisseur, e.numfou,
           c.code1, c.code2, c.code3 AS laize_mm, c.type AS type_code,
           c.des1, c.cua,
           m.libc1 AS lib_erp, m.libt1 AS lib_tech_erp, m.libt2 AS cond_erp
    FROM lif_ligne l
    JOIN cdf_ligne c
      ON c.numero = l.numero AND c.ligne = l.ligne AND c.corbeille = 0
    LEFT JOIN cdf_entete e
      ON e.numero = l.numero AND e.corbeille = 0
    LEFT JOIN mat_mat m
      ON m.code1 = c.code1 AND m.code2 = c.code2
     AND m.type = c.type - 2 AND m.corbeille = 0
    WHERE l.corbeille = 0
      AND c.type IN (%s)
      -- Filtre sur la SAISIE, pas sur la date de livraison. `amjl` est la date
      -- portée sur le bon, et le magasin saisit souvent plusieurs jours après :
      -- relevé du 10/09/2026, 28566 saisie le 07/09 pour une livraison du
      -- 21/07, 28520 saisie le 02/09 pour le 25/08. Filtrer sur `amjl`
      -- écartait POUR TOUJOURS une réception livrée avant la mise en service
      -- mais saisie après. `id` suit l'ordre de création des lignes (`dtem`
      -- bouge à chaque modification) : une ligne est prise si elle a été
      -- créée après la dernière ligne dont la saisie est antérieure à la date.
      AND l.id > (SELECT COALESCE(MAX(x.id), 0) FROM lif_ligne x
                   WHERE substr(x.dtem, 1, 10) < ?)
    ORDER BY l.amjl DESC, l.numero DESC, l.ligne
"""


def date_de_mise_en_service(conn):
    """Le jour a partir duquel les receptions entrent en stock, ou None.

    Vide par defaut, et c'est voulu : rien ne doit entrer avant que quelqu'un
    ait choisi le jour de bascule. Le stock actuel de MyStock est la reference.
    """
    try:
        r = conn.execute(
            "SELECT valeur FROM stock_config WHERE cle = ?", (CLE_DEPUIS,)
        ).fetchone()
    except Exception:
        return None
    v = (r["valeur"] if r else "") or ""
    return v.strip()[:10] or None


def _appariements(conn):
    return {
        (r["code1"], r["code2"], int(r["type_code"])): int(r["matiere_id"])
        for r in conn.execute(
            "SELECT code1, code2, type_code, matiere_id FROM erp_article_matiere"
        ).fetchall()
    }


def ml_variantes(conn):
    """Longueur de bobine de chaque article RVGI porte par une variante active."""
    try:
        return {
            (r["rvgi_code1"], r["rvgi_code2"], int(r["rvgi_type_code"])): r["ml_bobine"]
            for r in conn.execute(
                """SELECT rvgi_code1, rvgi_code2, rvgi_type_code, ml_bobine FROM mp_variantes
                    WHERE actif = 1 AND rvgi_code1 IS NOT NULL AND ml_bobine > 0"""
            ).fetchall()
        }
    except Exception:
        return {}


def _matieres(conn):
    cols = {r[1] for r in conn.execute("PRAGMA table_info(matieres_premieres)").fetchall()}
    a_l_unite = ("COALESCE(stock_a_l_unite, 0)" if "stock_a_l_unite" in cols else "0")
    unite_cpt = "unite_comptage" if "unite_comptage" in cols else "NULL"
    return [dict(r) for r in conn.execute(
        "SELECT id, categorie, sous_section, reference, designation,"
        "       metres_lineaires_par_bobine, unites_par_palette,"
        "       %s AS stock_a_l_unite, %s AS unite_comptage"
        " FROM matieres_premieres WHERE COALESCE(actif, 1) = 1" % (a_l_unite, unite_cpt)
    ).fetchall()]


def _deja_integrees(conn):
    return {int(r["lif_id"]) for r in conn.execute(
        "SELECT lif_id FROM erp_reception_integree").fetchall()}


def _annulees(conn):
    """Derniere annulation de chaque ligne, ou {} si la table manque encore."""
    try:
        return {int(r["lif_id"]): {"annule_at": r["annule_at"], "annule_par": r["annule_par"]}
                for r in conn.execute(
                    "SELECT lif_id, annule_at, annule_par FROM erp_reception_annulee "
                    "ORDER BY id")}
    except Exception:
        return {}


def _candidates(matieres, type_code):
    """Les matieres qu'un type RVGI peut designer, et elles seules."""
    cat, sous, _ = perimetre_de(type_code)
    return [m for m in matieres
            if (m.get("categorie") or "").strip().lower() == cat
            and (sous is None or (m.get("sous_section") or "").strip() == sous)]


def lignes_a_integrer(conn, conn_erp, limite=300):
    """Les receptions RVGI qui n'ont pas encore rejoint le stock.

    Chaque ligne dit tout ce qu'il faut pour decider : la matiere appariee s'il
    y en a une, les candidates proposees sinon, la quantite traduite dans
    l'unite du magasin, le regime d'entree et ce qui manque encore.

    Ne prend RIEN tant que la date de mise en service n'est pas posee.
    """
    depuis = date_de_mise_en_service(conn)
    if not depuis:
        return {"depuis": None, "lignes": [], "total": 0,
                "message": "Aucune date de mise en service : l'intégration est à l'arrêt."}

    types = ",".join(str(t) for t in sorted(set(PERIMETRE) | set(PERIMETRE_SOUS_CONDITION)))
    brut = conn_erp.execute(_SQL_LIGNES % types, (depuis,)).fetchall()

    appar = _appariements(conn)
    matieres = _matieres(conn)
    par_id = {m["id"]: m for m in matieres}
    ml_var = ml_variantes(conn)
    faites = _deja_integrees(conn)
    annulees = _annulees(conn)
    details = details_matieres(conn)

    lignes = []
    for r in brut:
        if int(r["lif_id"]) in faites:
            continue
        type_code = int(r["type_code"])
        cle = (r["code1"], r["code2"], type_code)
        mid = appar.get(cle)
        matiere = par_id.get(mid) if mid else None
        if mid and matiere is None:
            # Apparie a une matiere desactivee (doublon fusionne) : la ligne
            # redevient a apparier, avec des propositions, au lieu d'afficher
            # une matiere morte qu'on ne peut que delier.
            mid = None
        libelle = ((r["lib_erp"] or r["des1"] or "") + " " + (r["cond_erp"] or "")).strip()
        # Affiche : le libelle TECHNIQUE de l'article (`libt1`, celui du
        # fournisseur), pas le commercial (`libc1`) -- c'est lui qui dit ce qui
        # est livre. Le commercial reste la base du rapprochement, parce que la
        # reference MyStock est elle aussi un libelle commercial.
        libelle_tech = ((r["lib_tech_erp"] or r["des1"] or r["lib_erp"] or "") + " "
                        + (r["cond_erp"] or "")).strip()
        candidates = [] if matiere else _candidates(matieres, type_code)
        propositions = proposer(libelle, candidates) if candidates else []
        if type_code in PERIMETRE_SOUS_CONDITION and not matiere:
            if not propositions or propositions[0]["score"] < SEUIL_SOUS_CONDITION:
                continue
        _habiller(propositions, details)
        deja = {p["matiere_id"] for p in propositions}
        autres = _habiller(
            [{"matiere_id": m["id"], "reference": m.get("reference"),
              "designation": m.get("designation")}
             for m in sorted(candidates, key=lambda m: (m.get("reference") or "").lower())
             if m["id"] not in deja], details)

        conv = (convertir(type_code, r["qte"], matiere, r["cond_erp"], ml_var.get(cle))
                if matiere else
                {"quantite": None, "unite": None, "detail": None,
                 "alerte": None, "manque": []})
        manque = list(conv.get("manque") or [])
        if not matiere:
            manque.insert(0, "Article RVGI non apparié à une référence MySifa")

        lignes.append({
            "lif_id": int(r["lif_id"]),
            "numero": r["numero"], "ligne": r["ligne"],
            "amjl": (r["amjl"] or "")[:10],
            "ref_br": r["ref_br"], "fournisseur": r["fournisseur"], "numfou": r["numfou"],
            "article": "%s/%s" % (r["code1"], r["code2"]),
            "code1": r["code1"], "code2": r["code2"], "type_code": type_code,
            "libelle": libelle or None,
            "libelle_technique": libelle_tech or None,
            "laize_mm": _f(r["laize_mm"]),
            "qte_rvgi": _f(r["qte"]),
            "matiere_id": mid,
            "matiere_ref": (matiere or {}).get("reference"),
            "matiere_designation": (matiere or {}).get("designation"),
            "propositions": propositions,
            "preselection": (propositions[0]["matiere_id"]
                             if propositions and propositions[0]["score"] >= SEUIL_PRESELECTION
                             else None),
            "autres_matieres": autres,
            "famille": perimetre_de(type_code)[0],
            "sous_section": perimetre_de(type_code)[1],
            "annulation": annulees.get(int(r["lif_id"])),
            "quantite": conv.get("quantite"),
            "unite": conv.get("unite"),
            "detail": conv.get("detail"),
            "alerte": conv.get("alerte"),
            "regime": perimetre_de(type_code)[2],
            "manque": manque,
            "integrable": bool(matiere) and conv.get("quantite") is not None,
        })
        if len(lignes) >= limite:
            break

    return {"depuis": depuis, "lignes": lignes, "total": len(lignes), "message": None}


# ── Historique : ce qui est deja entre ──────────────────────────────────────
#
# Une ligne par reception RVGI integree. Deux moments et deux personnes : la
# saisie dans l'ERP (`lif_ligne.dtem`, `lif_ligne.operateur` -- un numero, le
# miroir ne porte pas la table du personnel) et l'entree dans MySifa
# (`erp_reception_integree.integre_at` / `integre_par`). La date de livraison
# du bon (`amjl`) est une troisieme date, souvent anterieure de plusieurs jours.

_SQL_HISTO_ERP = """
    SELECT l.id AS lif_id, l.dtem, l.operateur, l.ref AS ref_br,
           c.code1, c.code2, c.type AS type_code, c.des1,
           e.rs AS fournisseur, m.libc1 AS lib_erp, m.libt1 AS lib_tech_erp
    FROM lif_ligne l
    LEFT JOIN cdf_ligne c
      ON c.numero = l.numero AND c.ligne = l.ligne AND c.corbeille = 0
    LEFT JOIN cdf_entete e
      ON e.numero = l.numero AND e.corbeille = 0
    LEFT JOIN mat_mat m
      ON m.code1 = c.code1 AND m.code2 = c.code2
     AND m.type = c.type - 2 AND m.corbeille = 0
    WHERE l.id IN (%s)
"""


def historique(conn, conn_erp=None, limite=300, validees=None):
    """Les receptions RVGI deja entrees en stock, la plus recente en tete.

    `validees` : True ne rend que les lignes relues, False que celles qui
    attendent une validation (elles s'affichent dans la file « Depuis l'ERP »),
    None les deux.
    """
    # `matiere_fsc` arrive par migration : une base qui ne l'a pas encore
    # (tests, instance en retard) doit garder son historique.
    cols_mp = {r[1] for r in conn.execute("PRAGMA table_info(matieres_premieres)")}
    expr_fsc = "COALESCE(mp.matiere_fsc, 0)" if "matiere_fsc" in cols_mp else "0"
    cols_i = {r[1] for r in conn.execute("PRAGMA table_info(erp_reception_integree)")}
    expr_valide = ("i.valide_at, i.valide_par, " if "valide_at" in cols_i
                   else "NULL AS valide_at, NULL AS valide_par, ")
    # Base sans la migration : rien n'est encore a valider, l'historique reste
    # ce qu'il etait.
    filtre = ""
    if validees is not None and "valide_at" in cols_i:
        filtre = "WHERE i.valide_at IS %s NULL " % ("NOT" if validees else "")
    elif validees is False:
        return []
    try:
        rows = conn.execute(
            "SELECT i.lif_id, i.numero, i.ligne, i.amjl, i.qte_rvgi, i.matiere_id, "
            "       i.laize_id, i.quantite, i.unite, i.regime, i.integre_at, i.integre_par, "
            "       " + expr_valide +
            "       i.reception_id, " + expr_fsc + " AS matiere_fsc, "
            "       mp.reference AS matiere_ref, mp.designation AS matiere_designation, "
            "       lz.label AS laize_label "
            "FROM erp_reception_integree i "
            "LEFT JOIN matieres_premieres mp ON mp.id = i.matiere_id "
            "LEFT JOIN mp_laizes lz ON lz.id = i.laize_id "
            + filtre +
            "ORDER BY i.integre_at DESC, i.lif_id DESC LIMIT ?",
            (int(limite),),
        ).fetchall()
    except Exception:
        return []
    lignes = [dict(r) for r in rows]
    erp = {}
    if conn_erp is not None and lignes:
        ids = [int(l["lif_id"]) for l in lignes]
        try:
            for r in conn_erp.execute(_SQL_HISTO_ERP % ",".join("?" * len(ids)), ids).fetchall():
                erp[int(r["lif_id"])] = r
        except Exception:
            erp = {}
    for l in lignes:
        r = erp.get(int(l["lif_id"]))
        l["saisie_erp"] = (r["dtem"] or "")[:16] if r else None
        l["operateur_erp"] = r["operateur"] if r else None
        l["fournisseur"] = r["fournisseur"] if r else None
        l["ref_br"] = r["ref_br"] if r else None
        l["article"] = ("%s/%s" % (r["code1"], r["code2"])) if r and r["code1"] else None
        l["libelle"] = ((r["lib_erp"] or r["des1"] or "").strip() or None) if r else None
        l["libelle_technique"] = ((r["lib_tech_erp"] or r["des1"] or r["lib_erp"] or "").strip()
                                  or None) if r else None
    return lignes


# ── Ecriture : apparier, puis integrer ──────────────────────────────────────

def apparier(conn, code1, code2, type_code, matiere_id, auteur=None, origine="manuel",
             libelle_technique=None):
    """Lie un article RVGI a une matiere MyStock. `matiere_id` vide delie.

    La cle est le triplet. Rien n'est verifie sur la categorie de la matiere :
    l'utilisateur voit deja des candidates restreintes a ce que le type peut
    designer, et lui interdire un choix hors liste l'empecherait de corriger un
    cas que le perimetre n'a pas prevu.
    """
    from datetime import datetime

    code1 = str(code1 or "").strip()
    code2 = str(code2 or "").strip()
    if not code1 or not code2:
        raise ValueError("Article RVGI incomplet.")
    try:
        type_code = int(type_code)
    except (TypeError, ValueError):
        raise ValueError("Type d'article invalide.")

    if matiere_id in (None, "", 0):
        conn.execute(
            "DELETE FROM erp_article_matiere WHERE code1=? AND code2=? AND type_code=?",
            (code1, code2, type_code))
        _rattacher_variante(conn, code1, code2, type_code, None, auteur)
        return {"code1": code1, "code2": code2, "type_code": type_code, "matiere_id": None}

    mid = int(matiere_id)
    if conn.execute("SELECT 1 FROM matieres_premieres WHERE id=?", (mid,)).fetchone() is None:
        raise ValueError("Matière MySifa inconnue.")
    conn.execute(
        "INSERT INTO erp_article_matiere "
        "(code1, code2, type_code, matiere_id, origine, created_at, created_by_name) "
        "VALUES (?,?,?,?,?,?,?) "
        "ON CONFLICT(code1, code2, type_code) DO UPDATE SET "
        "  matiere_id = excluded.matiere_id, origine = excluded.origine, "
        "  created_at = excluded.created_at, created_by_name = excluded.created_by_name",
        (code1, code2, type_code, mid, origine,
         datetime.now().isoformat(timespec="seconds"), auteur or ""))
    _rattacher_variante(conn, code1, code2, type_code, mid, auteur, libelle_technique)
    return {"code1": code1, "code2": code2, "type_code": type_code, "matiere_id": mid}


def _rattacher_variante(conn, code1, code2, type_code, matiere_id, auteur, libelle=None):
    """L'article apparié est une variante fournisseur de la matière (page matière).

    `libelle` : le libelle TECHNIQUE de l'article RVGI. Sans lui, une variante
    neuve prenait la designation de la matiere -- un libelle commercial, la ou
    la variante doit dire ce que le fournisseur livre (1225/0001, 09/12/2026).
    """
    import sqlite3
    try:
        from app.services import mp_variantes
        mp_variantes.rattacher_article(conn, code1, code2, type_code, matiere_id, auteur,
                                       libelle=(str(libelle).strip() or None) if libelle else None)
    except sqlite3.OperationalError:
        pass  # table mp_variantes absente : migration pas encore passée


def _laize_id(conn, valeur_mm):
    """L'identifiant de la laize, creee a la volee si l'ERP en annonce une neuve.

    Une laize inconnue n'est pas une anomalie : c'est une bobine que SIFA
    commande pour la premiere fois. Refuser l'entree pour cette raison bloquerait
    une reception parfaitement normale.
    """
    from datetime import datetime

    try:
        v = float(valeur_mm)
    except (TypeError, ValueError):
        return None
    if v <= 0:
        return None
    r = conn.execute(
        "SELECT id FROM mp_laizes WHERE ABS(valeur_mm - ?) < 0.5 ORDER BY id LIMIT 1", (v,)
    ).fetchone()
    if r:
        return int(r["id"])
    cur = conn.execute(
        "INSERT INTO mp_laizes (valeur_mm, label, actif, created_at) VALUES (?,?,1,?)",
        (v, "%g mm" % v, datetime.now().isoformat(timespec="seconds")))
    return int(cur.lastrowid)


def integrer(conn, ligne, user, appliquer_mouvement):
    """Fait entrer une ligne de reception dans MyStock, une fois et une seule.

    `appliquer_mouvement` est `stock.appliquer_mouvement_mp`, passe en argument
    plutot qu'importe : ce module ne doit pas dependre du routeur, et surtout
    l'ecriture du stock reste le chemin CANONIQUE de MyStock. En ouvrir un
    sixieme ferait diverger la mise a jour de `mp_stock` le jour ou l'un des
    deux changerait.

    Deux regimes, decides par `PERIMETRE` :

    - **direct** -- cartons, palettes, mandrins, adhesifs. Personne ne les
      scanne : le mouvement d'entree part tout de suite.
    - **attente** -- les bobines. On cree une reception MyStock SANS bobine,
      portant la quantite attendue ; le stock ne bougera qu'au scan du magasin.
      C'est ce scan qui relie plus tard la bobine consommee en production a son
      certificat FSC, par `stock_reception_items.code_barre`. Entrer les bobines
      directement ferait un stock juste et une tracabilite muette.

    Ne committe pas : l'appelant maitrise sa transaction.
    """
    from datetime import datetime

    lif_id = int(ligne["lif_id"])
    if conn.execute("SELECT 1 FROM erp_reception_integree WHERE lif_id=?",
                    (lif_id,)).fetchone():
        raise ValueError("Cette réception a déjà été intégrée.")
    if not ligne.get("integrable"):
        raise ValueError("; ".join(ligne.get("manque") or ["Ligne non intégrable."]))

    matiere_id = int(ligne["matiere_id"])
    quantite = float(ligne["quantite"])
    regime = ligne.get("regime") or perimetre_de(ligne["type_code"])[2]
    laize_id = _laize_id(conn, ligne.get("laize_mm")) if regime == "attente" else None
    maintenant = datetime.now().isoformat(timespec="seconds")
    auteur = (user or {}).get("nom") or (user or {}).get("email") or ""
    origine = "Réception RVGI %s/%s du %s" % (
        ligne.get("numero"), ligne.get("ligne"), ligne.get("amjl") or "?")

    mouvement_id = reception_id = None

    if regime == "direct":
        res = appliquer_mouvement(
            conn, user, matiere_id, "entree", quantite,
            laize_id=None, note=origine)
        mouvement_id = res.get("mouvement_id")
    else:
        if laize_id is None:
            raise ValueError("Laize absente de la ligne de réception — bobine non intégrable.")
        _lier_laize(conn, matiere_id, laize_id)
        res = appliquer_mouvement(
            conn, user, matiere_id, "entree", quantite,
            laize_id=laize_id, note=origine)
        mouvement_id = res.get("mouvement_id")
        # Le fournisseur par son numéro RVGI, pas par la raison sociale : MyProd
        # rejoint la fiche (et son certificat FSC) sur le nom MySifa, qui n'est
        # pas toujours celui de RVGI (« Likexin » / « SHENZHEN LIKEXIN… »).
        from app.services.fournisseurs_fusion import par_numero_rvgi
        fournisseur_id = par_numero_rvgi(conn, ligne.get("numfou"))
        fournisseur_nom = ligne.get("fournisseur")
        if fournisseur_id is not None:
            r_f = conn.execute("SELECT nom FROM fournisseurs_fsc WHERE id=?", (fournisseur_id,)).fetchone()
            fournisseur_nom = (r_f[0] if r_f else None) or fournisseur_nom
        cur = conn.execute(
            "INSERT INTO stock_receptions "
            "(created_at, created_by, created_by_name, note, nb_bobines, fournisseur, "
            " fsc_type_claim, lot_numero, rvgi_cde, rvgi_bl, rvgi_qte_attendue, "
            " rvgi_lif_id, rvgi_matiere_id, rvgi_laize_id) "
            "VALUES (?,?,?,?,0,?,?,?,?,?,?,?,?,?)",
            (maintenant, (user or {}).get("email"), auteur, origine,
             fournisseur_nom, "non_fsc",
             "RVGI-%s-%s" % (ligne.get("numero"), ligne.get("ligne")),
             str(ligne.get("numero") or "")[:30], str(ligne.get("ref_br") or "")[:60],
             quantite, lif_id, matiere_id, laize_id))
        reception_id = int(cur.lastrowid)
        if fournisseur_id is not None and "fournisseur_id" in {
                c[1] for c in conn.execute("PRAGMA table_info(stock_receptions)")}:
            conn.execute("UPDATE stock_receptions SET fournisseur_id=? WHERE id=?",
                         (fournisseur_id, reception_id))

    conn.execute(
        "INSERT INTO erp_reception_integree "
        "(lif_id, numero, ligne, amjl, qte_rvgi, matiere_id, laize_id, quantite, "
        " unite, regime, mouvement_id, reception_id, integre_at, integre_par) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (lif_id, ligne.get("numero"), ligne.get("ligne"), ligne.get("amjl"),
         ligne.get("qte_rvgi"), matiere_id, laize_id, quantite, ligne.get("unite"),
         regime, mouvement_id, reception_id, maintenant, auteur))
    # Une entree faite a la main l'a ete par quelqu'un qui avait la ligne sous
    # les yeux : elle vaut validation. Celles de la synchro (utilisateur sans
    # id) attendent qu'une personne les relise -- voir `valider`.
    if (user or {}).get("id") is not None:
        try:
            conn.execute("UPDATE erp_reception_integree SET valide_at=?, valide_par=? "
                         "WHERE lif_id=?", (maintenant, auteur, lif_id))
        except Exception:
            pass  # migration pas encore passee : la ligne restera a valider

    return {"lif_id": lif_id, "regime": regime, "quantite": quantite,
            "unite": ligne.get("unite"), "mouvement_id": mouvement_id,
            "reception_id": reception_id,
            "message": ("Entrée en stock." if regime == "direct"
                        else "Entrée en stock — les codes-barres se rattachent au scan.")}


def annuler(conn, lif_id, user, appliquer_mouvement, motif=None):
    """Defait l'entree en stock d'une reception validee par erreur.

    Le stock est repris par une SORTIE qui pointe le mouvement d'entree
    (`annule_mouvement_id`) : le journal des mouvements garde l'aller et le
    retour, rien n'est efface. La ligne quitte `erp_reception_integree` et
    revient dans la file ; `erp_reception_annulee` l'empeche d'y etre reprise
    automatiquement par `integrer_tout`.

    Refuse une reception de bobines deja scannees : leurs codes-barres portent
    la tracabilite FSC, les retirer du stock en silence la rendrait muette.

    Ne committe pas.
    """
    from datetime import datetime

    lif_id = int(lif_id)
    i = conn.execute("SELECT * FROM erp_reception_integree WHERE lif_id=?",
                     (lif_id,)).fetchone()
    if i is None:
        raise ValueError("Réception absente de l'historique — déjà annulée ?")
    i = dict(i)
    reception_id = i.get("reception_id")
    if reception_id:
        n = conn.execute("SELECT COUNT(*) FROM stock_reception_items WHERE reception_id=?",
                         (reception_id,)).fetchone()[0]
        if n:
            raise ValueError("%d bobine(s) déjà scannée(s) sur cette réception — "
                             "les retirer d'abord du stock." % n)

    origine = "%s %s/%s du %s" % (
        motif or "Annulation réception RVGI",
        i.get("numero"), i.get("ligne"), i.get("amjl") or "?")
    q = float(i.get("quantite") or 0)
    mouvement_id = None
    if q > 0 and i.get("matiere_id"):
        res = appliquer_mouvement(
            conn, user, int(i["matiere_id"]), "sortie", q,
            laize_id=i.get("laize_id"), note=origine,
            annule_mouvement_id=i.get("mouvement_id"),
            autoriser_negatif=True)
        mouvement_id = res.get("mouvement_id")
    if reception_id:
        conn.execute("DELETE FROM stock_receptions WHERE id=? AND COALESCE(nb_bobines, 0) = 0",
                     (reception_id,))

    auteur = (user or {}).get("nom") or (user or {}).get("email") or ""
    conn.execute(
        "INSERT INTO erp_reception_annulee (lif_id, matiere_id, laize_id, quantite, unite, "
        " regime, integre_at, integre_par, mouvement_id, annule_at, annule_par) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (lif_id, i.get("matiere_id"), i.get("laize_id"), q, i.get("unite"), i.get("regime"),
         i.get("integre_at"), i.get("integre_par"), mouvement_id,
         datetime.now().isoformat(timespec="seconds"), auteur))
    conn.execute("DELETE FROM erp_reception_integree WHERE lif_id=?", (lif_id,))
    return {"lif_id": lif_id, "matiere_id": i.get("matiere_id"), "quantite": q,
            "unite": i.get("unite"), "mouvement_id": mouvement_id}


def valider(conn, lif_id, user, valide=True):
    """Marque une reception entree en stock comme relue par `user`.

    La synchro fait entrer le stock sans attendre personne ; cette validation
    ne le bouge pas, elle dit qui a verifie la ligne (article, quantite, BL).
    `valide=False` retire la validation -- l'erreur se corrige, elle ne
    s'efface pas : le journal d'audit garde les deux gestes.

    Ne committe pas.
    """
    from datetime import datetime

    lif_id = int(lif_id)
    i = conn.execute("SELECT lif_id, valide_at FROM erp_reception_integree WHERE lif_id=?",
                     (lif_id,)).fetchone()
    if i is None:
        raise ValueError("Réception absente de l'historique — annulée entre-temps ?")
    if valide:
        auteur = (user or {}).get("nom") or (user or {}).get("email") or ""
        maintenant = datetime.now().isoformat(timespec="seconds")
        conn.execute("UPDATE erp_reception_integree SET valide_at=?, valide_par=? WHERE lif_id=?",
                     (maintenant, auteur, lif_id))
        return {"lif_id": lif_id, "valide_at": maintenant, "valide_par": auteur}
    conn.execute("UPDATE erp_reception_integree SET valide_at=NULL, valide_par=NULL WHERE lif_id=?",
                 (lif_id,))
    return {"lif_id": lif_id, "valide_at": None, "valide_par": None}


def _lier_laize(conn, matiere_id, laize_id):
    """Rattache la laize a la matiere si ce n'est pas deja fait.

    Une laize neuve annoncee par l'ERP n'est liee a aucune matiere : sans ce
    lien, la fiche matiere n'afficherait pas le stock qu'on vient d'entrer.
    """
    try:
        conn.execute(
            "INSERT OR IGNORE INTO mp_matiere_laizes (matiere_id, laize_id) VALUES (?, ?)",
            (int(matiere_id), int(laize_id)))
    except Exception:
        pass


def integrer_tout(conn, conn_erp, user, appliquer_mouvement, limite=500):
    """Fait entrer toutes les receptions integrables, sans clic.

    Appele juste apres la reconstruction du miroir. « Integrable » veut dire
    appariee et convertible : une ligne dont l'article RVGI n'est rattache a
    aucune matiere reste dans la file, parce que l'appariement, lui, reste une
    decision humaine (arbitrage du 04/09/2026). Une ligne en echec n'empeche
    pas les autres.

    Ne committe pas.
    """
    file = lignes_a_integrer(conn, conn_erp, limite=limite)
    faites, refusees, en_attente = [], [], 0
    for ligne in file["lignes"]:
        if not ligne.get("integrable"):
            en_attente += 1
            continue
        # Annulee a la main : elle ne rentre qu'a la main, sinon la synchro
        # suivante referait l'erreur qu'on vient de defaire.
        if ligne.get("annulation"):
            en_attente += 1
            continue
        try:
            faites.append(integrer(conn, ligne, user, appliquer_mouvement))
        except Exception as e:  # une ligne ne bloque jamais les autres
            refusees.append({"lif_id": ligne["lif_id"],
                             "motif": getattr(e, "detail", None) or str(e)})
    return {"depuis": file.get("depuis"), "integrees": faites,
            "refusees": refusees, "non_appariees": en_attente}


# ── Rapprochement : ce que l'ERP a defait apres l'integration ──────────────
#
# Une reception entree en stock pouvait ensuite etre supprimee ou corrigee dans
# RVGI sans que MySifa le sache : la synchro ne regardait que les lignes
# NOUVELLES. Releve de l'inventaire du 08/12/2026 : trois lignes supprimees
# puis ressaisies le 14/10 (glassine 470 : 325 170 m, Eco 470 : 36 240 m,
# velin 570 : 151 318 m) restaient en stock a cote de leur ressaisie, et la
# quantite de 6081/1, baissee de 289 180 a 270 980 m dans l'ERP, n'avait
# jamais suivi.
#
# `rapprocher` tourne apres chaque reconstruction du miroir. Une ligne absente
# du miroir ou mise a la corbeille est annulee (meme chemin qu'a la main : une
# sortie qui pointe l'entree, trace dans `erp_reception_annulee`). Une quantite
# modifiee fait l'objet d'un mouvement pour la difference, dans la meme unite
# qu'a l'integration (regle de trois sur la quantite convertie).

SEUIL_RETRAITS = 10      # au-dela, on suspend les retraits et on le dit
PART_MIROIR_MIN = 0.8    # part des lignes integrees que le miroir doit porter


def _lignes_lif(conn_erp, ids):
    """`lif_ligne` par id, corbeille comprise : une ligne absente n'y est pas."""
    res = {}
    ids = list(ids)
    for k in range(0, len(ids), 500):
        lot = ids[k:k + 500]
        for r in conn_erp.execute(
                "SELECT id, qte, corbeille FROM lif_ligne WHERE id IN (%s)"
                % ",".join("?" * len(lot)), lot).fetchall():
            res[int(r["id"])] = r
    return res


def rapprocher(conn, conn_erp, user, appliquer_mouvement, seuil_retraits=SEUIL_RETRAITS):
    """Reporte dans MyStock les receptions supprimees ou modifiees dans RVGI.

    Deux garde-fous, parce qu'un retrait de stock ne se voit pas :

    - un miroir qui ne porte plus l'essentiel des lignes integrees est un
      export rate, pas une vague de suppressions : rien n'est touche ;
    - plus de `seuil_retraits` lignes disparues d'un coup : les retraits sont
      suspendus et listes, une personne tranche.

    Une reception dont des bobines ont deja ete scannees n'est jamais retiree
    en silence (`annuler` refuse) : elle part dans `a_verifier`.

    Ne committe pas.
    """
    bilan = {"retirees": [], "modifiees": [], "a_verifier": [], "suspendu": None}
    integrees = [dict(r) for r in conn.execute(
        "SELECT lif_id, numero, ligne, amjl, qte_rvgi, quantite, matiere_id, laize_id, "
        "       reception_id FROM erp_reception_integree").fetchall()]
    if not integrees:
        return bilan
    erp = _lignes_lif(conn_erp, [i["lif_id"] for i in integrees])
    if len(erp) < PART_MIROIR_MIN * len(integrees):
        bilan["suspendu"] = ("Miroir RVGI incomplet (%d ligne(s) sur %d) — rapprochement suspendu."
                             % (len(erp), len(integrees)))
        return bilan

    def _supprimee(r):
        return r is None or (_f(r["corbeille"]) or 0) != 0 or _f(r["qte"]) is None

    disparues = [i for i in integrees if _supprimee(erp.get(int(i["lif_id"])))]
    if len(disparues) > seuil_retraits:
        bilan["suspendu"] = ("%d réception(s) disparues de RVGI d'un coup — retraits suspendus, "
                             "à vérifier." % len(disparues))
        bilan["a_verifier"] = [{"lif_id": i["lif_id"], "motif": "Supprimée dans RVGI"}
                               for i in disparues]
        disparues = []

    for i in disparues:
        conn.execute("SAVEPOINT rapprocher")
        try:
            res = annuler(conn, i["lif_id"], user, appliquer_mouvement,
                          motif="Réception supprimée dans RVGI")
            conn.execute("RELEASE SAVEPOINT rapprocher")
            bilan["retirees"].append(res)
        except Exception as e:
            conn.execute("ROLLBACK TO SAVEPOINT rapprocher")
            conn.execute("RELEASE SAVEPOINT rapprocher")
            bilan["a_verifier"].append({"lif_id": i["lif_id"],
                                        "motif": getattr(e, "detail", None) or str(e)})

    retirees = {int(r["lif_id"]) for r in bilan["retirees"]}
    for i in integrees:
        lif_id = int(i["lif_id"])
        r = erp.get(lif_id)
        if lif_id in retirees or _supprimee(r):
            continue
        avant, apres = _f(i["qte_rvgi"]), _f(r["qte"])
        q = _f(i["quantite"])
        if not avant or not apres or not q or abs(apres - avant) < 0.5:
            continue
        nouvelle = round(q * apres / avant, 4)
        delta = round(nouvelle - q, 6)
        note = "Réception RVGI %s/%s modifiée dans l'ERP : %s → %s" % (
            i.get("numero"), i.get("ligne"), _n(avant), _n(apres))
        conn.execute("SAVEPOINT rapprocher")
        try:
            mouvement_id = None
            if abs(delta) > 1e-6 and i.get("matiere_id"):
                res = appliquer_mouvement(
                    conn, user, int(i["matiere_id"]), "entree" if delta > 0 else "sortie",
                    abs(delta), laize_id=i.get("laize_id"), note=note,
                    autoriser_negatif=True)
                mouvement_id = res.get("mouvement_id")
            conn.execute("UPDATE erp_reception_integree SET qte_rvgi=?, quantite=? WHERE lif_id=?",
                         (apres, nouvelle, lif_id))
            if i.get("reception_id"):
                conn.execute("UPDATE stock_receptions SET rvgi_qte_attendue=? WHERE id=?",
                             (nouvelle, i["reception_id"]))
            conn.execute("RELEASE SAVEPOINT rapprocher")
            bilan["modifiees"].append({"lif_id": lif_id, "qte_avant": avant, "qte_apres": apres,
                                       "quantite_avant": q, "quantite_apres": nouvelle,
                                       "mouvement_id": mouvement_id})
        except Exception as e:
            conn.execute("ROLLBACK TO SAVEPOINT rapprocher")
            conn.execute("RELEASE SAVEPOINT rapprocher")
            bilan["a_verifier"].append({"lif_id": lif_id,
                                        "motif": getattr(e, "detail", None) or str(e)})
    return bilan


# ── Recherche : un article RVGI a referencer ────────────────────────────────
#
# Quand une recherche dans MyStock ne trouve rien, l'article existe souvent
# deja dans l'ERP : on le propose pour creer la reference MySifa a partir de
# lui, et l'appariement se fait dans la foulee. Le perimetre est celui des
# receptions -- un article hors perimetre ne pourrait jamais entrer en stock.
#
# Le filtre se fait en Python, sans accent ni casse : LIKE de SQLite ne plie
# que l'ASCII, et « velin » doit trouver « Vélin ». Le perimetre fait quelques
# centaines de fiches, la lecture complete ne coute rien.

def rechercher_articles(conn, conn_erp, q, limite=20):
    """Articles RVGI du perimetre dont le code ou le libelle contient `q`.

    Chaque article dit la categorie MyStock qu'il donnerait et, s'il est deja
    apparie, la matiere qui le porte.
    """
    termes = _sans_accent(q).lower().split()
    if not termes:
        return []
    types_mat = {t - 2: t for t in PERIMETRE}
    place = ",".join("?" * len(types_mat))
    rows = conn_erp.execute(
        "SELECT code1, code2, type, libc1, libt2, ref FROM mat_mat "
        "WHERE corbeille = 0 AND type IN (%s) "
        "ORDER BY CAST(code1 AS INTEGER), code2, type" % place,
        tuple(types_mat),
    ).fetchall()
    apparies = _appariements(conn)
    out = []
    for r in rows:
        code1 = str(r["code1"] or "").strip()
        code2 = str(r["code2"] or "").strip()
        foin = _sans_accent(" ".join(str(x or "") for x in (
            "%s/%s" % (code1, code2), r["libc1"], r["libt2"], r["ref"]))).lower()
        if not all(t in foin for t in termes):
            continue
        type_code = types_mat[int(r["type"])]
        cat, sous, _ = PERIMETRE[type_code]
        out.append({
            "code1": code1, "code2": code2, "type_code": type_code,
            "libelle": (r["libc1"] or "").strip(),
            "conditionnement": (r["libt2"] or "").strip() or None,
            "ref_fournisseur": (r["ref"] or "").strip() or None,
            "categorie": cat, "sous_section": sous,
            "matiere_id": apparies.get((code1, code2, type_code)),
        })
        if len(out) >= limite:
            break
    return out
