"""
Rapprochement automatique d'un devis et d'une entrée de planning.

POURQUOI CE MODULE EXISTE. Le planning porte plusieurs centaines de dossiers,
les devis arrivent par centaines du partage réseau, et relier les deux à la
main dossier par dossier ne se fera jamais. Sans rapprochement, la comparaison
devis/réel reste une promesse : elle marche sur les cinq dossiers qu'on aura
liés un jour de motivation.

CE QUE LE MOTEUR COMPARE (décision du 15/10/2026) : format, laize, client,
papier, colle et date. Le papier et la colle ne sont dans aucune case du
devis : le classeur maison ne les porte que dans sa feuille de référentiel. Ils
sont en revanche écrits dans le NOM DU FICHIER, que les commerciaux rédigent
tous de la même façon (« 50x60 mm thermique pro permanent M76 B5000 … »). Côté
planning, ils viennent de l'OF (`matiere`, `adhesif_label`).

RIEN N'EST CODÉ EN DUR. Les familles de papier (« thermique », « vélin »,
« couché »…) et les types de colle (« permanent », « enlevable »…) ne sont pas
une liste du code : ce sont les premiers mots des matières et des adhésifs que
les OF ont réellement portés (`vocabulaire()`). Une matière nouvelle entre dans
le vocabulaire le jour où un OF la mentionne.

CE QU'IL NE FAUT PAS FAIRE. Proposer au hasard. Une proposition fausse qu'on
confirme d'un clic par réflexe empoisonne la comparaison sans laisser de trace.
Le moteur se TAIT en cas de doute réel :

- le format est éliminatoire. Sans format des deux côtés, aucune proposition ;
- un papier ou une colle qui se contredisent (vélin contre thermique,
  enlevable contre permanent) interdisent la proposition : c'est un autre
  produit. Le devis reste listé dans la recherche, plus bas ;
- il faut un score minimum ET un écart net avec le deuxième devis candidat.

UNE EXCEPTION À L'ÉCART, ET ELLE EST VOULUE. Un même produit est redevisé
plusieurs fois (« … 05-10-2026.xlsx », puis « … 06-10-2026.xlsx »). Ces devis
sont identiques sur tout sauf la date, et l'écart avec le second n'existe
jamais. Quand les candidats ex aequo décrivent le MÊME produit — même nom de
fichier une fois la date et la quantité retirées — on retient la version la
plus récente antérieure à la production : c'est celle qui était en vigueur.

UN DEVIS PEUT SERVIR PLUSIEURS DOSSIERS. Un produit refabriqué dix fois l'est
sur le même devis : interdire au devis de servir deux entrées laissait neuf
dossiers sur dix sans rattachement.

VALIDATION AUTOMATIQUE (décision du 15/10/2026). Quand le devis retenu a le
même format, la même laize, le même client et la même matière que le dossier
— et aucune colle contraire —, le rattachement naît validé (vert) au lieu
d'attendre une confirmation. Sur le planning réel, ces cas-là se sont révélés
justes à la relecture : les faire confirmer un par un n'apprenait rien.

LE PRIX ET L'ARTICLE (décision du 25/12/2026). Un devis accepté donne son prix
au mille à la commande : quand les deux sont égaux, au même format et pour le
même client, le devis est désigné — il naît validé, et il départage les
versions d'un même devis. Un prix connu et DIFFÉRENT interdit au contraire la
validation automatique : la proposition reste orange et dit les deux prix. Le
prix vient de `devis_prix_commande`. L'article compte aussi : un devis déjà
rattaché à un autre dossier du même article est un candidat naturel.

SANS PRIX, RIEN NE SE VALIDE SEUL (décision du 27/12/2026). Un dossier dont on
ne connaît pas le prix vendu, ou un devis sans prix lisible, est proposé même
quand tout le reste est identique : c'est par là que des devis d'un autre
produit passaient pour justes. Le dernier prix vendu de l'article suffit ici,
puisque format, laize, client et matière concordent déjà.

LA QUANTITÉ COMMANDÉE (décision du 25/12/2026) aide à classer, jamais à
valider : un client commande souvent autre chose que ce qu'il a fait chiffrer.
Une quantité différente ne retire donc rien, et un devis que seule la quantité
fait sortir du lot est proposé, pas validé.

LE FORMAT SE LIT À DEUX ENDROITS : les cases du classeur, et le nom du fichier.
Le classeur note parfois la cote de coupe (64×64) quand le nom et l'OF portent
la cote commerciale (65×65).

Les liaisons décidées par quelqu'un ne sont jamais touchées. Un couple rejeté
n'est plus jamais reproposé (`rent_rejets`).
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime

# ── Barème ────────────────────────────────────────────────────────
# Sur 100. Le format pèse le plus : c'est la seule grandeur physique que les
# deux côtés mesurent de la même façon.
POIDS_FORMAT = 30
POIDS_CLIENT = 20
POIDS_PAPIER = 14
POIDS_LAIZE = 12
POIDS_COLLE = 10
POIDS_DATE = 10
POIDS_MOTS = 4
# Appoints, au-delà des 100 points (le score reste plafonné à 100). Le prix
# d'une commande pèse plus que celui, plus ancien, du dernier achat de l'article.
POIDS_PRIX = 25
POIDS_PRIX_ARTICLE = 12
POIDS_ARTICLE = 12
POIDS_QUANTITE = 8
# Quantité « identique » : à l'arrondi près d'un nombre entier de bobines.
TOLERANCE_QUANTITE = 0.02
# Un devis daté de plus d'un mois après la commande n'est pas celui que le
# client a accepté, même au bon prix : proposé, jamais validé d'office.
JOURS_APRES_COMMANDE_MAX = 30

# En dessous, on ne propose pas. Au-dessus, il faut encore devancer le second
# candidat de MARGE_MINIMALE : un ex aequo n'est pas une réponse (sauf
# versions successives du même devis, cf. en-tête).
SCORE_MINIMAL = 58
MARGE_MINIMALE = 10

# Un devis est chiffré peu avant la production qu'il chiffre. Plein points
# jusqu'à deux mois d'écart, puis décroissance jusqu'à un an et demi. Au-delà,
# le critère ne dit plus rien — il n'élimine pas pour autant : un marché
# annuel se produit longtemps après son devis.
JOURS_PLEIN = 60
JOURS_NEUTRE = 540

# Une famille de papier ou un type de colle n'entre dans le vocabulaire que
# s'il apparaît sur au moins ce nombre d'OF : une faute de frappe isolée ne
# doit pas devenir une famille.
OCCURRENCES_MINIMALES = 2

_SUFFIXES_JURIDIQUES = {
    "sa", "sas", "sasu", "sarl", "eurl", "sci", "snc", "gie", "scop",
    "ste", "societe", "cie", "co", "ltd", "gmbh", "bv", "nv", "spa", "srl",
}

# Mots trop répandus dans les noms de fichiers pour distinguer quoi que ce soit.
_MOTS_VIDES = {
    "mm", "cm", "ex", "coul", "couleurs", "couleur", "devis", "de",
    "la", "le", "les", "du", "des", "et", "en", "sur", "pour", "avec", "xlsx",
    "xls", "pdf", "bob", "bobine", "bobines", "etiquette", "etiquettes",
    "blanc", "blanche", "serie", "series", "copie", "qte", "ref", "adh",
    "sans", "ou", "un", "une",
}


def _sans_accents(txt: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", txt)
        if unicodedata.category(c) != "Mn"
    )


def _jetons(valeur) -> list[str]:
    """Mots en minuscules sans accents, lettres et chiffres séparés.

    « PP100 » donne « pp » et « 100 » : la famille du support se lit sans
    qu'on ait à connaître tous les grammages qui la suivent.
    """
    txt = _sans_accents(str(valeur or "")).lower()
    txt = re.sub(r"([a-z])(\d)", r"\1 \2", txt)
    txt = re.sub(r"(\d)([a-z])", r"\1 \2", txt)
    return [m for m in re.sub(r"[^a-z0-9]+", " ", txt).split() if m]


def normaliser_client(valeur) -> str:
    """« EP CONSULT  » et « Ep-Consult SAS » donnent la même chaîne."""
    mots = [m for m in _jetons(valeur) if m not in _SUFFIXES_JURIDIQUES]
    return " ".join(mots)


def _mots_significatifs(valeur) -> set:
    return {m for m in _jetons(valeur)
            if len(m) >= 3 and not m.isdigit() and m not in _MOTS_VIDES}


def _nombre(valeur):
    try:
        n = float(str(valeur).replace(",", ".")) if isinstance(valeur, str) else float(valeur)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def _proches(a: float, b: float, tolerance_rel: float = 0.015,
             tolerance_abs: float = 0.5) -> bool:
    """Deux cotes se valent si elles diffèrent de moins de 1,5 % ou de 0,5 mm."""
    return abs(a - b) <= max(tolerance_abs, tolerance_rel * max(a, b))


# ── Vocabulaire papier / colle, tiré des OF ───────────────────────
def vocabulaire(matieres, adhesifs) -> dict:
    """Familles de papier et types de colle, tels que les OF les écrivent.

    `matieres` / `adhesifs` : les libellés bruts des OF, un par OF (les
    doublons comptent : c'est la fréquence qui écarte les fautes de frappe).

    La famille est le premier mot du libellé (« THERMIQUE ECO » → thermique),
    le qualificatif le mot suivant (eco). Les types de colle sont les premiers
    mots des adhésifs (« Permanent 2028Y - 19 » → permanent), et les codes
    d'adhésif les nombres à quatre chiffres qu'ils portent (2028).
    """
    familles: dict[str, int] = {}
    qualifs: dict[str, set] = {}
    for lib in matieres or []:
        mots = [m for m in _jetons(lib) if not m.isdigit()]
        if not mots:
            continue
        familles[mots[0]] = familles.get(mots[0], 0) + 1
        if len(mots) > 1 and len(mots[1]) >= 2:
            qualifs.setdefault(mots[0], set()).add(mots[1])
    types: dict[str, int] = {}
    for lib in adhesifs or []:
        mots = [m for m in _jetons(lib) if not m.isdigit()]
        if mots:
            types[mots[0]] = types.get(mots[0], 0) + 1
    fams = {f for f, n in familles.items() if n >= OCCURRENCES_MINIMALES and len(f) >= 2}
    typs = {t for t, n in types.items() if n >= OCCURRENCES_MINIMALES and len(t) >= 3}
    # Un type de colle ne peut pas être aussi une famille de papier : un OF
    # « Couché Perm » ferait sinon de « couche » un type de colle.
    typs -= fams
    return {
        "familles": fams,
        "qualificatifs": {f: q for f, q in qualifs.items() if f in fams},
        "colles": typs,
    }


def _prefixe_commun(a: str, b: str) -> bool:
    """« pro » et « protege » désignent le même papier : le nom de fichier
    abrège ou développe librement ce que l'OF écrit."""
    if a == b:
        return True
    court, long_ = (a, b) if len(a) <= len(b) else (b, a)
    return len(court) >= 3 and long_.startswith(court)


def _codes_colle(valeur) -> set:
    return {m for m in _jetons(valeur) if m.isdigit() and len(m) == 4}


def caracteristiques_devis(devis: dict, voc: dict) -> dict:
    """Papier et colle lus dans le nom du fichier d'un devis."""
    mots = _jetons(devis.get("filename"))
    familles = [m for m in mots if m in voc.get("familles", ())]
    famille = familles[0] if familles else ""
    qualifs = voc.get("qualificatifs", {}).get(famille, set())
    qualif = ""
    if famille:
        i = mots.index(famille)
        for m in mots[i + 1:i + 3]:
            if any(_prefixe_commun(m, q) for q in qualifs):
                qualif = m
                break
    colles = []
    for m in mots:
        for t in voc.get("colles", ()):
            if _prefixe_commun(m, t) and t not in colles:
                colles.append(t)
    return {
        "famille": famille,
        "qualificatif": qualif,
        "colles": colles,
        "codes_colle": _codes_colle(devis.get("filename")),
    }


def caracteristiques_entree(entree: dict, voc: dict) -> dict:
    """Papier et colle d'une entrée de planning, lus dans son OF."""
    mat = [m for m in _jetons(entree.get("matiere")) if not m.isdigit()]
    famille = mat[0] if mat and mat[0] in voc.get("familles", ()) else ""
    qualif = mat[1] if famille and len(mat) > 1 else ""
    colle = ""
    adh = [m for m in _jetons(entree.get("adhesif")) if not m.isdigit()]
    for m in adh[:1] + mat:
        trouve = next((t for t in voc.get("colles", ()) if _prefixe_commun(m, t)), "")
        if trouve:
            colle = trouve
            break
    return {
        "famille": famille,
        "qualificatif": qualif,
        "colle": colle,
        "codes_colle": _codes_colle(entree.get("adhesif")),
    }


# « 50x60 mm », « 105,5 X 148 » ; « 38 mm RONDS » est un 38×38.
_RE_FORMAT_NOM = re.compile(r"(?<![\d.,])(\d{1,3}(?:[.,]\d{1,2})?)\s*(?:mm\s*)?[x×]\s*"
                            r"(\d{1,3}(?:[.,]\d{1,2})?)(?![\d]|[.,]\d)", re.I)
_RE_ROND_NOM = re.compile(r"(?<![\d.,])(\d{1,3}(?:[.,]\d{1,2})?)\s*(?:mm\s*)?ronde?s?\b", re.I)


def cotes_du_nom(filename) -> list:
    """Les cotes écrites dans le nom du fichier, triées ; [] si illisibles."""
    m = _RE_FORMAT_NOM.search(str(filename or ""))
    if m:
        return _cotes(m.group(1), m.group(2))
    m = _RE_ROND_NOM.search(str(filename or ""))
    return _cotes(m.group(1), m.group(1)) if m else []


# ── Critères ──────────────────────────────────────────────────────
def _cotes(a, b) -> list:
    return sorted(x for x in (_nombre(a), _nombre(b)) if x)


def _score_format(d: list, e: list) -> tuple[float, str]:
    """Compare deux couples de cotes SANS tenir compte de l'ordre.

    `d` / `e` : les cotes triées (`_cotes`), préparées une fois par devis et
    par entrée — le moteur évalue des centaines de milliers de couples."""
    if len(d) != 2 or len(e) != 2:
        return 0.0, ""
    if _proches(d[0], e[0]) and _proches(d[1], e[1]):
        return POIDS_FORMAT, "format %g×%g" % (e[0], e[1])
    return 0.0, ""


def _score_laize(devis, entree) -> tuple[float, str]:
    ld, le = _nombre(devis.get("laize")), _nombre(entree.get("laize"))
    if ld is None or le is None:
        return 0.0, ""
    if _proches(ld, le, 0.02, 2.0):
        return POIDS_LAIZE, "laize %g" % le
    return -POIDS_LAIZE, ""


def _score_client(cd: str, ce: str, nom: str) -> tuple[float, str]:
    """Le client du devis est souvent vide : son absence ne pénalise pas.

    `cd` / `ce` : noms normalisés (`normaliser_client`), `nom` : celui du
    planning, tel qu'affiché dans le motif."""
    if not cd or not ce:
        return 0.0, ""
    if cd == ce or cd.replace(" ", "") == ce.replace(" ", ""):
        return POIDS_CLIENT, "client %s" % nom
    court, long_ = (cd, ce) if len(cd) <= len(ce) else (ce, cd)
    if len(court) >= 4 and (court in long_ or court.replace(" ", "") in long_.replace(" ", "")):
        return POIDS_CLIENT * 0.8, "client %s" % nom
    # Premier mot commun d'au moins cinq lettres : « Maitre Coq - Arrivé » et
    # « MAITRE COQ ».
    md, me = cd.split(), ce.split()
    if md and me and md[0] == me[0] and len(md[0]) >= 5:
        return POIDS_CLIENT * 0.6, "client %s" % nom
    # Les mêmes mots dans un autre ordre : « ARRIVE - Maitre coq » et
    # « Maitre Coq - Arrivé SAS ». Tous ceux du nom le plus court, et au moins
    # deux : un seul mot commun (« France », « Services ») ne prouve rien.
    sd, se = ({m for m in l if len(m) >= 3 and not m.isdigit()} for l in (md, me))
    petit, grand = (sd, se) if len(sd) <= len(se) else (se, sd)
    if len(petit) >= 2 and petit <= grand:
        return POIDS_CLIENT * 0.8, "client %s" % nom
    return 0.0, ""


def meme_client(a: str, b: str) -> bool:
    """Deux noms normalisés qui désignent visiblement le même client."""
    return _score_client(a, b, "")[0] > 0


def meme_format(devis: dict, entree: dict) -> bool:
    e = _cotes(entree.get("format_l"), entree.get("format_h"))
    return any(_score_format(d, e)[0] > 0 for d in (
        _cotes(devis.get("format_h"), devis.get("format_v")), cotes_du_nom(devis.get("filename"))))


def meme_laize(devis: dict, entree: dict) -> bool:
    return _score_laize(devis, entree)[0] > 0


def _client_equivalent(cd: str, entree: dict) -> str:
    """« decide », « prix » ou « » — voir `devis_clients_equivalents`."""
    sources = {src for nom, src in (entree.get("clients_equivalents") or {}).items()
               if cd and meme_client(cd, nom)}
    return "decide" if "decide" in sources else ("prix" if sources else "")


def _eur(n) -> str:
    return ("%.2f" % n).replace(".", ",") + " €"


def tolerance_prix(vendu: dict, v: float) -> float:
    """Le centime ; 0,5 % quand le prix vient d'une bobine, dont le tarif est
    lui-même arrondi (18,80 € les 750 pour 25,02 € le mille au devis)."""
    return max(0.0051, 0.005 * v) if v in (vendu.get("bobine") or {}) else 0.0051


def _dit_prix(vendu: dict, v: float) -> str:
    b = (vendu.get("bobine") or {}).get(v)
    return _eur(v) + (" (%s)" % b if b else "")


def _score_prix(devis: dict, entree: dict) -> tuple[float, str, bool | None]:
    """Prix au mille du devis contre celui de la commande.

    Troisième valeur : True (égaux, prix de la commande), False (différents),
    None (on ne sait pas, ou prix d'une vente antérieure de l'article)."""
    vendu, chiffres = entree.get("prix_vendu") or {}, devis.get("prix_mille") or []
    if not vendu.get("prix") or not chiffres:
        return 0.0, "", None
    egal = next((v for v in vendu["prix"] for c in chiffres
                 if abs(v - c) <= tolerance_prix(vendu, v)), None)
    if vendu.get("fort"):
        if egal is not None:
            return POIDS_PRIX, "prix %s identique à la %s" % (_dit_prix(vendu, egal), vendu["source"]) \
                if not vendu["source"].startswith("marché") \
                else "prix %s identique au %s" % (_dit_prix(vendu, egal), vendu["source"]), True
        v, proche = min(((v, c) for v in vendu["prix"] for c in chiffres), key=lambda t: abs(t[0] - t[1]))
        return 0.0, "prix différent : %s vendu, %s au devis" % (_dit_prix(vendu, v), _eur(proche)), False
    if vendu.get("facture"):
        # Ce que le client a payé : aussi parlant que la commande pour choisir,
        # mais jamais « égal », donc jamais suffisant pour valider seul.
        if egal is not None:
            return POIDS_PRIX, "prix %s %s" % (_eur(egal), vendu["dit"]), None
        proche = min(chiffres, key=lambda c: abs(c - vendu["prix"][0]))
        return 0.0, "prix différent : %s %s, %s au devis" % (
            _eur(vendu["prix"][0]), vendu["dit"], _eur(proche)), False
    if egal is not None:
        return POIDS_PRIX_ARTICLE, "prix %s du dernier achat de l'article" % _dit_prix(vendu, egal), None
    return 0.0, "", None


def _milliers(n) -> str:
    return "{:,.0f}".format(n).replace(",", " ")


def _score_quantite(devis: dict, entree: dict) -> tuple[float, str, bool | None]:
    """Quantité du devis contre celle de l'article, ou de toute la commande."""
    vendu, chiffre = entree.get("prix_vendu") or {}, _nombre(devis.get("qte_etiquettes"))
    q = vendu.get("quantites") or {}
    connues = [v for v in (q.get("article"), q.get("commande")) if v]
    if not connues or not chiffre:
        return 0.0, "", None
    if any(abs(v - chiffre) <= TOLERANCE_QUANTITE * chiffre for v in connues):
        return POIDS_QUANTITE, "quantité commandée identique (%s)" % _milliers(chiffre), True
    return 0.0, "%s commandées, %s au devis" % (
        _milliers(min(connues, key=lambda v: abs(v - chiffre))), _milliers(chiffre)), False


def _jours_apres_commande(devis: dict, entree: dict) -> int:
    """De combien de jours le devis suit la commande ; 0 s'il la précède ou qu'on l'ignore."""
    vendu = entree.get("prix_vendu") or {}
    dd, dc = _jour(devis.get("date_devis")), _jour(vendu.get("jour"))
    return max(0, (dd - dc).days) if vendu.get("fort") and dd and dc else 0


def _score_article(devis: dict, entree: dict) -> tuple[float, str]:
    if int(devis.get("id") or 0) in (entree.get("devis_article") or ()):
        return POIDS_ARTICLE, "article %s déjà rattaché à ce devis" % (entree.get("ref_produit") or "").strip()
    return 0.0, ""


def _score_papier(cd: dict, ce: dict) -> tuple[float, str]:
    if not cd["famille"] or not ce["famille"]:
        return 0.0, ""
    if cd["famille"] != ce["famille"]:
        # Thermique contre vélin : ce n'est pas le même produit.
        return -POIDS_PAPIER, ""
    if cd["qualificatif"] and ce["qualificatif"]:
        if _prefixe_commun(cd["qualificatif"], ce["qualificatif"]):
            return POIDS_PAPIER, "papier %s %s" % (ce["famille"], ce["qualificatif"])
        # Thermique éco contre thermique pro : même famille, autre papier.
        return POIDS_PAPIER * 0.2, ""
    return POIDS_PAPIER * 0.7, "papier %s" % ce["famille"]


def _score_colle(cd: dict, ce: dict) -> tuple[float, str]:
    if not cd["colles"] or not ce["colle"]:
        return 0.0, ""
    if ce["colle"] not in cd["colles"]:
        return -POIDS_COLLE, ""
    pts, motif = POIDS_COLLE * 0.8, "colle %s" % ce["colle"]
    communs = cd["codes_colle"] & ce["codes_colle"]
    if communs:
        pts, motif = POIDS_COLLE, motif + " " + sorted(communs)[0]
    return pts, motif


def _jour(valeur) -> datetime | None:
    txt = str(valeur or "").strip()[:10]
    try:
        return datetime.strptime(txt, "%Y-%m-%d")
    except ValueError:
        return None


def _date_entree(entree):
    return _jour(entree.get("planned_start")) or _jour(entree.get("debut_production"))


def _score_date(dd, dp) -> tuple[float, str]:
    """Un devis précède sa production. Ce critère nuance, il n'élimine jamais."""
    if dd is None or dp is None:
        return 0.0, ""
    ecart = (dp - dd).days
    if ecart < -3:
        return -POIDS_DATE * 0.5, ""
    ecart = max(0, ecart)
    if ecart <= JOURS_PLEIN:
        return POIDS_DATE, "devis %d j avant" % ecart
    if ecart >= JOURS_NEUTRE:
        return 0.0, ""
    reste = (JOURS_NEUTRE - ecart) / (JOURS_NEUTRE - JOURS_PLEIN)
    return POIDS_DATE * reste, ""


def _score_mots(mots_devis: set, mots_entree: set, deja: set) -> tuple[float, str]:
    """Les noms de fichiers portent le produit (« tabac », « RONDS »). Un
    appoint qui départage deux formats identiques, jamais une preuve."""
    communs = (mots_devis & mots_entree) - deja
    if not communs:
        return 0.0, ""
    part = min(1.0, len(communs) / 2.0)
    return POIDS_MOTS * part, "mots communs : " + ", ".join(sorted(communs)[:3])


def _prep_devis(devis: dict, voc: dict) -> dict:
    """Ce qui ne dépend que du devis, calculé une fois par passage du moteur.

    Rangé dans le dict lui-même, et rattaché au vocabulaire utilisé : un autre
    vocabulaire recalcule."""
    p = devis.get("_rp")
    if p is None or p["voc"] is not voc:
        p = {"voc": voc,
             "cotes": _cotes(devis.get("format_h"), devis.get("format_v")),
             "cotes_nom": cotes_du_nom(devis.get("filename")),
             "car": caracteristiques_devis(devis, voc),
             "client": normaliser_client(devis.get("client")),
             "mots": _mots_significatifs(devis.get("filename")),
             "jour": _jour(devis.get("date_devis"))}
        devis["_rp"] = p
    return p


def _prep_entree(entree: dict, voc: dict) -> dict:
    p = entree.get("_rp")
    if p is None or p["voc"] is not voc:
        p = {"voc": voc,
             "cotes": _cotes(entree.get("format_l"), entree.get("format_h")),
             "car": caracteristiques_entree(entree, voc),
             "client": normaliser_client(entree.get("client")),
             "nom": (entree.get("client") or "").strip(),
             "mots": (_mots_significatifs(entree.get("description"))
                      | _mots_significatifs(entree.get("ref_produit"))),
             "jour": _date_entree(entree)}
        entree["_rp"] = p
    return p


def evaluer(devis: dict, entree: dict, voc: dict | None = None) -> dict:
    """Score d'un couple (devis, entrée de planning) et motif lisible.

    `fond` est le score SANS la date : deux versions d'un même devis ont le
    même fond, c'est ce qui permet de les départager par la date seule.
    """
    voc = voc or {}
    pd, pe = _prep_devis(devis, voc), _prep_entree(entree, voc)
    s_format, m_format = _score_format(pd["cotes"], pe["cotes"])
    if s_format <= 0:
        s_format, m_format = _score_format(pd["cotes_nom"], pe["cotes"])
    if s_format <= 0:
        return {"score": 0.0, "fond": 0.0, "motif": "", "format_ok": False,
                "contradiction": False, "identique": False, "prix_egal": None,
                "client_ok": False, "client_deduit": False, "criteres": [],
                "socle": 0.0, "qte_egale": False}

    cd, ce = pd["car"], pe["car"]
    total, motifs = s_format, [m_format]
    s_papier, s_colle = _score_papier(cd, ce), _score_colle(cd, ce)
    s_client = _score_client(pd["client"], pe["client"], pe["nom"])
    client_deduit = equivalent = False
    if s_client[0] <= 0 and pe["client"]:
        source = _client_equivalent(pd["client"], entree)
        if source:
            nom = (devis.get("client") or "").strip()
            equivalent, client_deduit = True, source == "prix"
            s_client = ((POIDS_CLIENT, "client %s = %s, d'après vos rattachements" % (pe["nom"], nom))
                        if source == "decide" else
                        (POIDS_CLIENT * 0.8, "client %s = %s, déduit de commandes au même prix" % (pe["nom"], nom)))
    s_laize = _score_laize(devis, entree)
    s_prix, m_prix, prix_egal = _score_prix(devis, entree)
    s_article = _score_article(devis, entree)
    for pts, motif in (s_client, s_laize, s_papier, s_colle, (s_prix, m_prix), s_article):
        total += pts
        if motif:
            motifs.append(motif)
    contradiction = s_papier[0] < 0 or s_colle[0] < 0
    # Un client équivalent ne valide qu'avec le prix : sous le nom du groupe, il
    # y a souvent plusieurs papiers au même format (SNV / LDC, 2 erreurs sur 5).
    # « Même matière » : même famille, et même qualificatif quand l'OF en
    # porte un (thermique éco ≠ thermique pro ; « Couché » seul suffit).
    meme_matiere = bool(cd["famille"]) and cd["famille"] == ce["famille"] and bool(
        not ce["qualificatif"]
        or (cd["qualificatif"] and _prefixe_commun(cd["qualificatif"], ce["qualificatif"])))
    identique = (not contradiction and meme_matiere and s_laize[0] > 0
                 and s_client[0] >= POIDS_CLIENT * 0.8 and not equivalent
                 and prix_egal is not False)
    utilises = {cd["famille"], cd["qualificatif"], *cd["colles"]}
    pts, motif = _score_mots(pd["mots"], pe["mots"], utilises)
    total += pts
    if motif:
        motifs.append(motif)
    fond = total
    pts, motif = _score_date(pd["jour"], pe["jour"])
    total += pts
    if motif:
        motifs.append(motif)
    # Hors de `fond` : la quantité varie d'une version à l'autre du même devis.
    # Un devis fait bien après la commande reprend souvent sa quantité : il
    # chiffre la suivante, ce n'est pas un indice.
    pts, m_qte, qte_egale = _score_quantite(devis, entree)
    qte_compte = bool(qte_egale) and _jours_apres_commande(devis, entree) <= JOURS_APRES_COMMANDE_MAX
    pts = pts if qte_compte else 0.0
    if qte_compte:
        motifs.append(m_qte)
    borne = lambda v: round(max(0.0, min(100.0, v)), 1)
    return {
        "score": borne(total + pts),
        "socle": borne(total),              # la note sans la quantité
        "qte_egale": qte_compte,
        "fond": round(fond, 1),
        "motif": " · ".join(m for m in motifs if m),
        "format_ok": True,
        "contradiction": contradiction,
        "identique": identique,
        "prix_egal": prix_egal,
        "prix_retrouve": s_prix > 0,        # prix de la commande, ou du dernier achat de l'article
        "client_ok": s_client[0] > 0,
        "client_deduit": client_deduit,
        "criteres": _criteres(devis, entree, pd, pe, s_client, s_laize, s_papier, s_colle,
                              m_prix, prix_egal) + [
            {"cle": "quantité", "etat": {True: "ok", False: "non", None: "inconnu"}[qte_egale],
             "detail": m_qte or "quantité de la commande ou du devis inconnue"}],
    }


def _criteres(devis, entree, pd, pe, s_client, s_laize, s_papier, s_colle, m_prix, prix_egal) -> list[dict]:
    """Ce qui concorde, ce qui diffère, ce qu'on ignore — pour l'écran.

    « inconnu » n'est pas un écart : l'information manque d'un côté, et le dire
    évite de prendre un devis à 52 % pour un devis qui contredit le dossier."""
    def dire(cle, pts, connu, ok="", non="", manque=""):
        etat = "ok" if pts > 0 else ("non" if connu else "inconnu")
        return {"cle": cle, "etat": etat, "detail": {"ok": ok, "non": non, "inconnu": manque}[etat]}

    cd, ce = pd["car"], pe["car"]
    ld, le = _nombre(devis.get("laize")), _nombre(entree.get("laize"))
    vendu, chiffres = entree.get("prix_vendu") or {}, devis.get("prix_mille") or []
    papier_ok = s_papier[0] if s_papier[1] else 0      # même famille, autre papier : un écart
    mots = lambda c: " ".join(x for x in (c["famille"], c["qualificatif"]) if x)
    prix = {"cle": "prix", "etat": "inconnu", "detail":
            "aucun prix au mille dans RVGI" if not vendu.get("prix") else "aucun prix lu dans le devis"}
    if m_prix:
        prix = {"cle": "prix", "etat": "non" if prix_egal is False else "ok", "detail": m_prix}
    elif vendu.get("prix") and chiffres:
        prix["detail"] = "seul un achat antérieur de l'article est connu, à un autre prix"
    return [
        {"cle": "format", "etat": "ok", "detail": ""},
        dire("client", s_client[0], pd["client"] and pe["client"], s_client[1],
             "%s au dossier, %s au devis" % (pe["nom"], (devis.get("client") or "").strip()), "client non lu au devis"),
        dire("laize", s_laize[0], ld and le, s_laize[1],
             "%g au dossier, %g au devis" % (le or 0, ld or 0), "laize absente d'un côté"),
        dire("papier", papier_ok, cd["famille"] and ce["famille"], s_papier[1],
             "%s au dossier, %s au devis" % (mots(ce), mots(cd)),
             "OF sans matière, ou pas encore lié" if not ce["famille"] else "papier non lu au devis"),
        dire("colle", s_colle[0], cd["colles"] and ce["colle"], s_colle[1],
             "%s au dossier, %s au devis" % (ce["colle"], " / ".join(cd["colles"])),
             "OF sans colle, ou pas encore lié" if not ce["colle"] else "colle non lue au devis"),
        prix,
    ]


# ── Versions successives d'un même devis ──────────────────────────
_RE_DATE_FICHIER = re.compile(r"\d{1,2}[-_.]\d{1,2}[-_.]\d{2,4}")


def signature_produit(filename) -> str:
    """Le nom du fichier sans sa date, ses quantités ni son extension.

    « 50x60 thermique pro M76 B5000 3.705.000 12-10-2026.xlsx » et la même
    chose datée du 05-10 donnent la même signature : ce sont deux versions du
    même devis, pas deux produits.
    """
    txt = re.sub(r"\.(xlsx|xlsm|xls|pdf|png|jpe?g)$", "", str(filename or ""), flags=re.I)
    txt = _RE_DATE_FICHIER.sub(" ", txt)
    txt = re.sub(r"\d{1,3}(?:[. ]\d{3})+", " ", txt)   # 3.705.000, 1 000 000
    txt = re.sub(r"\b\d{5,}\b", " ", txt)
    return " ".join(m for m in _jetons(txt) if m not in {"ex", "qte"})


def _plus_recente_version(candidats: list[dict], devis_par_id: dict, entree: dict):
    """Parmi des versions d'un même devis, celle en vigueur à la production.

    Rend None si les candidats ne sont pas des versions d'un même produit :
    dans ce cas l'ex aequo est un vrai doute, et le moteur se tait.
    """
    # Même client, même format, même prix que la commande : peu importe alors
    # que le nom de fichier ait changé d'une version à l'autre.
    au_prix = [c for c in candidats if c.get("prix_egal") and c.get("client_ok")]
    if au_prix:
        haut = max(c["fond"] for c in au_prix)
        candidats = [c for c in au_prix if haut - c["fond"] < MARGE_MINIMALE]
    else:
        sigs = {signature_produit(devis_par_id[c["devis_id"]].get("filename")) for c in candidats}
        fonds = {c["fond"] for c in candidats}
        if len(sigs) != 1 or max(fonds) - min(fonds) > 0.5:
            return None
    # À prix et produit égaux, celle qui porte la quantité commandée.
    candidats = [c for c in candidats if c.get("qte_egale")] or candidats
    # La version en vigueur est celle d'avant la COMMANDE quand on en connaît
    # la date : un devis refait entre la commande et la production n'est pas
    # celui que le client a signé.
    vendu = entree.get("prix_vendu") or {}
    dp = (_jour(vendu.get("jour")) if vendu.get("fort") else None) or _date_entree(entree)

    def cle(c):
        d = _jour(devis_par_id[c["devis_id"]].get("date_devis"))
        if d is None:
            return (2, 0)
        if dp is None or d <= dp:
            return (0, -d.toordinal())      # antérieure : la plus récente
        return (1, d.toordinal())           # postérieure : la plus proche
    return sorted(candidats, key=cle)[0]


# ── Classement et propositions ────────────────────────────────────
def classer_pour_entree(devis_rows, entree: dict, limite: int = 8,
                        voc: dict | None = None) -> list[dict]:
    """Les devis plausibles pour UN dossier, du plus au moins probable."""
    voc = voc or {}
    e = _prep_entree(entree, voc)["cotes"]
    classes = []
    for dv in devis_rows:
        pd = _prep_devis(dv, voc)
        if len(e) != 2 or not any(len(d) == 2 and _proches(d[0], e[0])
                                  for d in (pd["cotes"], pd["cotes_nom"])):
            continue
        note = evaluer(dv, entree, voc)
        if note["score"] <= 0:
            continue
        classes.append({
            "devis_id": int(dv.get("id")),
            "score": note["score"],
            "fond": note["fond"],
            "motif": note["motif"],
            "contradiction": note["contradiction"],
            "identique": note["identique"],
            "prix_egal": note["prix_egal"],
            "prix_retrouve": note["prix_retrouve"],
            "client_ok": note["client_ok"],
            "client_deduit": note["client_deduit"],
            "criteres": note["criteres"],
            "socle": note["socle"],
            "qte_egale": note["qte_egale"],
        })
    classes.sort(key=lambda c: (-c["score"], -c["devis_id"]))
    return classes[:limite]


def meilleur_devis(devis_rows, entree: dict, voc: dict | None = None,
                   exclus: set | None = None) -> dict | None:
    """La proposition pour une entrée, ou None si le doute est réel.

    `exclus` : les devis déjà rejetés pour cette entrée.
    """
    exclus = exclus or set()
    lignes = [d for d in devis_rows if int(d.get("id")) not in exclus]
    classes = [c for c in classer_pour_entree(lignes, entree, limite=50, voc=voc)
               if not c["contradiction"] or (c.get("prix_egal") and c.get("client_ok"))]
    # Un devis de ce client est au prix facturé : les autres, à un autre prix,
    # ne sont pas le bon, même avec une laize ou une date plus proches.
    if (entree.get("prix_vendu") or {}).get("facture"):
        classes = [c for c in classes if c["prix_retrouve"] and c["client_ok"]] or classes
    # Papier ou colle contraires, mais client et prix de la commande : l'OF ou
    # le nom du fichier se trompe. À confirmer par quelqu'un, jamais validé.
    avec = _choisir(classes, lignes, entree)
    # Le même choix sans regarder la quantité : s'il diffère, c'est elle qui a
    # tranché, et elle ne valide rien.
    sans = _choisir(sorted(({**c, "score": c["socle"], "qte_egale": False} for c in classes),
                           key=lambda c: (-c["score"], -c["devis_id"])), lignes, entree)
    choix = avec or sans
    if choix is None:
        return None
    meme = bool(avec and sans and avec["devis_id"] == sans["devis_id"])
    return {**choix, "par_quantite": not meme,
            "ambigu": bool(choix.get("ambigu") or (meme and sans.get("ambigu")))}


def _choisir(classes: list[dict], lignes: list[dict], entree: dict) -> dict | None:
    if not classes or classes[0]["score"] < SCORE_MINIMAL:
        return None
    tete = classes[0]
    serres = [c for c in classes if tete["score"] - c["score"] < MARGE_MINIMALE]
    par_id = {int(d.get("id")): d for d in lignes}
    if len(serres) == 1:
        return tete
    choix = _plus_recente_version(serres, par_id, entree)
    if choix is None:
        return None
    if choix.get("prix_egal"):
        au_prix = [c for c in serres if c.get("prix_egal") and c.get("client_ok")]
        n = len(au_prix)
        # Même prix mais fichiers différents (« Correction … », autre
        # conditionnement) : on propose, quelqu'un tranche.
        versions = {signature_produit(par_id[c["devis_id"]].get("filename")) for c in au_prix}
        return {**choix, "ambigu": len(versions) > 1, "motif": choix["motif"]
                + (" · version en vigueur parmi %d devis au même prix" % n if n > 1 else "")}
    return {**choix, "motif": choix["motif"]
            + " · version la plus récente de %d devis identiques" % len(serres)}


def _doute_sur(devis: dict, entree: dict) -> str:
    """Ce qui empêche de valider sans relecture un devis pourtant bien classé."""
    apres = _jours_apres_commande(devis, entree)
    if apres > JOURS_APRES_COMMANDE_MAX:
        return "devis fait %d j après la commande" % apres
    nom, e = cotes_du_nom(devis.get("filename")), _cotes(entree.get("format_l"), entree.get("format_h"))
    cases = _cotes(devis.get("format_h"), devis.get("format_v"))
    # Le classeur et son nom se contredisent franchement (110×50, « 110x150 ») :
    # au-delà des quelques millimètres d'une cote de coupe.
    if len(nom) == 2 and len(cases) == 2 and len(e) == 2 \
            and max(abs(a - b) for a, b in zip(nom, cases)) > 5:
        return "format %s dans le nom du fichier, %s dans le classeur" % (
            "×".join("%g" % c for c in nom), "×".join("%g" % c for c in cases))
    return ""


def _raisons_du_doute(p: dict, raison: str) -> str:
    """Pourquoi une proposition attend quelqu'un, en clair sous son bandeau."""
    c = {x["cle"]: x for x in p.get("criteres") or []}
    dit = [("" if k == "prix" else k + " : ") + c[k]["detail"]
           for k in ("prix", "papier", "colle", "laize", "client")
           if k in c and c[k]["etat"] == "non"]
    if raison:
        dit.append(raison)
    if p.get("client_deduit"):
        dit.append(c.get("client", {}).get("detail") or "client déduit des prix")
    if p.get("ambigu"):
        dit.append("plusieurs devis au même prix")
    if p.get("par_quantite"):
        dit.append("choisi d'après la quantité commandée")
    if not dit:
        manque = [k for k in ("papier", "colle", "laize", "prix") if c.get(k, {}).get("etat") == "inconnu"]
        dit.append("%s (inconnu d'un côté)" % ", ".join(manque) if manque
                   else "aucun prix de commande pour le confirmer")
    return " · ".join(d for d in dit if d)


def proposer(devis_rows, entrees_rows, deja_liees, voc: dict | None = None,
             rejets: dict | None = None) -> list[dict]:
    """Les propositions à écrire, pour l'ensemble du planning.

    `deja_liees` : entrées dont la liaison a été décidée par quelqu'un. On n'y
    touche pas.
    `rejets` : {planning_entry_id: {devis_id, …}} — couples refusés à l'écran.
    """
    exclues = {int(x) for x in (deja_liees or [])}
    par_id = {int(d.get("id")): d for d in devis_rows}
    rejets = rejets or {}
    retenus = []
    for en in entrees_rows:
        eid = int(en.get("id") or 0)
        if not eid or eid in exclues:
            continue
        p = meilleur_devis(devis_rows, en, voc, rejets.get(eid))
        if p:
            raison = _doute_sur(par_id[p["devis_id"]], en)
            doute = raison or p.get("client_deduit") or p.get("ambigu") or p.get("contradiction") \
                or p.get("par_quantite")
            au_prix = bool(p.get("prix_egal") and p.get("client_ok") and not doute)
            identique = bool(p.get("identique") and p.get("prix_retrouve") and not doute)
            retenus.append({
                "devis_id": p["devis_id"],
                "planning_entry_id": eid,
                "score": p["score"],
                "motif": p["motif"] + (" · " + raison if raison else ""),
                "doute": "" if au_prix or identique else _raisons_du_doute(p, raison),
                "valide": au_prix or identique,
                "valide_par": "prix" if au_prix else ("identique" if identique else None),
            })
    return retenus
