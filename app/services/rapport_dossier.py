"""
Compte-rendu de dossier de production — centralisation.

Ce que la production d'un dossier a produit comme information est aujourd'hui
eclate sur cinq tables et quatre ecrans : les temps et le metrage dans
`production_data`, l'info prod de cloture dans `dossier_info_prod`, les
commentaires de saisie figes dans `produit_series`, les seuils d'arret franchis
et le mot du conducteur dans `arret_seuils_franchis`, les non-conformites dans
`nc_dossiers`. Personne ne voit l'ensemble, et surtout pas celui qui l'a ecrit.

Ce module assemble le tout en un objet unique par dossier, et agrege ces objets
par machine et par semaine pour le retour a l'atelier.

Deux principes de conception :

1. `conn` et rien d'autre. Aucun import de `database`, `config` ou FastAPI :
   le module se teste sur une base sqlite en memoire (voir
   `tests/test_rapport_dossier.py`) et les codes d'operation arrivent en
   parametres, jamais en dur.

2. Les chiffres reprennent les conventions du rapport hebdomadaire qui
   precedait ce module (`app/services/weekly_report.py`, supprime le
   28/08/2026 — voir l'historique git), pour qu'un dossier n'affiche jamais
   deux valeurs selon l'ecran :

   - duree d'une saisie = ecart avec la saisie suivante DU MEME OPERATEUR,
     saisies annulees exclues (`est_annule`) ;
   - temps de production = somme des saisies de categorie `production` ;
   - metrage du dossier = somme des ecarts de compteur (fin - debut) par
     cycle, exactement comme `dossier_stats._enrich_metrage` qui alimente
     `produit_series.metrage_m` et la liste des saisies de MyProd.

   Une seule chose est calculee plus largement, et elle est nommee autrement :
   l'ancien rapport intitulait « calage » le seul code 02, alors que le
   referentiel compte plusieurs codes de calage et de changement. Ici la ligne
   s'appelle « calage et changements » et couvre toute la categorie.

Sur le plafonnement : l'ecart entre deux saisies n'est pas plafonne, comme dans
l'ancien rapport hebdomadaire. Mais une journee terminee sans code de fin
laisse une saisie ouverte jusqu'au lendemain, et le temps qui en sort n'est pas
du temps machine. Ces ecarts sont donc comptes dans `minutes` ET isoles dans
`minutes_douteuses`, ce qui permet a l'ecran de le dire au lieu de le taire.
"""

from __future__ import annotations
from app.services import machines_type as _mtype

import json
import re
import unicodedata
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple

# Au-dela de cet ecart entre deux saisies d'un meme operateur, on ne regarde
# plus un arret machine mais une fin de journee. Meme valeur que
# `app/services/arret_seuils.py`.
ECART_MAX_MIN = 480.0


# Categories du referentiel operations.json, telles qu'elles sont stockees sur
# chaque saisie (`production_data.operation_category`). Lire la colonne plutot
# que le fichier : c'est la categorie au moment de la saisie qui fait foi.
CAT_PRODUCTION = "production"
CAT_CALAGE = "calage"
CAT_ARRET = "arret"
CAT_NETTOYAGE = "nettoyage"
CAT_PAUSE = "pause"

LIBELLES_CATEGORIES: Dict[str, str] = {
    CAT_PRODUCTION: "Production",
    CAT_CALAGE: "Calage et changements",
    CAT_ARRET: "Arrets",
    CAT_NETTOYAGE: "Nettoyage",
    CAT_PAUSE: "Pauses",
    "appro": "Approvisionnement",
    "technique": "Intervention technique",
    "personnel": "Entrees et sorties",
}

# Les cinq etats que Saisieprod affiche aux operateurs. La frise parle la meme
# langue et reprend les memes couleurs (`.mst-*` de mysifa_prod_core.css) : une
# seconde legende pour dire la meme chose serait une charge inutile a l'atelier.
# Appro et intervention technique tombent dans « arret » — la machine est
# arretee ; le detail exact reste dans l'infobulle et dans le tableau Arrets.
STATUT_SAISIE = {
    CAT_PRODUCTION: "production",
    CAT_CALAGE: "calage",
    CAT_ARRET: "arret",
    "appro": "arret",
    "technique": "arret",
    CAT_NETTOYAGE: "nettoyage",
    CAT_PAUSE: "autre",
    "personnel": "autre",
    "annulation": "autre",
}


def statut_saisie(categorie: str) -> str:
    return STATUT_SAISIE.get(_txt(categorie).lower(), "autre")


# Categories qui pesent sur la disponibilite machine — celles dont on parle a
# l'atelier. `pause` et `personnel` en sont volontairement exclues : ce n'est
# pas la machine qui s'arrete, c'est la journee qui s'organise.
CATEGORIES_COUTEUSES = (CAT_ARRET, "appro", "technique")


# En dessous de ces seuils, une cadence est arithmetiquement juste et
# statistiquement vide : 499 m sortis en 4 min 13 s donnent 118,8 m/min, et la
# ligne pese autant dans le tableau qu'un dossier de 50 000 m. Le chiffre reste
# affiche — c'est l'ECART au repere qu'on ne calcule plus.
METRAGE_MIN_CADENCE = 1000.0
MINUTES_MIN_CADENCE = 15.0

# Plafond de plausibilite machine. Il ne sert pas a juger une bonne serie mais
# a jeter les lignes impossibles : `produit_series` porte des metrages qui sont
# le compteur machine entier (90 351 374 m sur 4 h), soit 365 943 m/min.
# Comme les codes d'operation, il arrive en parametre (`vitesse_max`) : la
# source est `config.PROD_VITESSE_MAX_M_MIN`. Cette valeur ne sert que de
# defaut aux appels sans configuration (tests sur base en memoire).
VITESSE_MAX_PLAUSIBLE = 200.0


# ─── Utilitaires ─────────────────────────────────────────────────────────────

def machines_demandees(valeur: Any) -> List[str]:
    """Normalise une demande de machines : chaine, liste ou rien.

    Un point de production regarde parfois une machine, parfois deux, parfois
    tout l'atelier. Les trois cas passent par la meme brique — une liste vide
    veut dire « toutes », et c'est le seul sens qu'elle ait jamais.
    """
    if valeur is None:
        return []
    if isinstance(valeur, str):
        valeur = [valeur]
    vues, out = set(), []
    for v in valeur:
        nom = _txt(v)
        if not nom:
            continue
        cle = nom.strip().lower()
        if cle in vues:
            continue
        vues.add(cle)
        out.append(nom)
    return out


def _filtre_machines(machines: List[str], params: List[Any]) -> str:
    """Fragment SQL `AND machine IN (...)`, insensible a la casse et aux blancs."""
    if not machines:
        return ""
    params.extend(m.strip().lower() for m in machines)
    trous = ",".join("?" * len(machines))
    return f" AND TRIM(LOWER(COALESCE(machine,''))) IN ({trous})"


def _est_demandee(machine: str, machines: List[str]) -> bool:
    if not machines:
        return True
    return _txt(machine).strip().lower() in {m.strip().lower() for m in machines}


def _table_existe(conn, nom: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nom,)
    ).fetchone() is not None


def _colonnes(conn, table: str) -> set:
    if not _table_existe(conn, table):
        return set()
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _f(valeur: Any, defaut: float = 0.0) -> float:
    try:
        return float(valeur)
    except (TypeError, ValueError):
        return defaut


def _txt(valeur: Any) -> str:
    return ("" if valeur is None else str(valeur)).strip()


def _dt(valeur: Any) -> Optional[datetime]:
    """`date_operation` est stocke en '%Y-%m-%dT%H:%M:%S', heure Paris."""
    s = _txt(valeur)
    if not s:
        return None
    s = s.replace(" ", "T")[:19]
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def mediane(valeurs: Sequence[float]) -> Optional[float]:
    vals = sorted(v for v in valeurs if v is not None)
    if not vals:
        return None
    n = len(vals)
    milieu = n // 2
    if n % 2:
        return float(vals[milieu])
    return (float(vals[milieu - 1]) + float(vals[milieu])) / 2.0


def _ecart_pct(valeur: Optional[float], repere: Optional[float]) -> Optional[float]:
    if valeur is None or not repere:
        return None
    return (float(valeur) - float(repere)) / float(repere) * 100.0


def _minutes_txt(minutes: Optional[float]) -> str:
    """'95' -> '1 h 35'. Sert aussi bien a l'ecran qu'a la feuille imprimee."""
    if minutes is None:
        return "—"
    m = int(round(float(minutes)))
    if m < 60:
        return f"{m} min"
    h, reste = divmod(m, 60)
    return f"{h} h" if reste == 0 else f"{h} h {reste:02d}"


# ─── Saisies et temps ────────────────────────────────────────────────────────

def _saisies(conn, no_dossier: str) -> List[Dict[str, Any]]:
    """Saisies non annulees du dossier, triees par operateur puis par date.

    L'ordre importe : la duree d'une saisie est l'ecart avec la suivante du
    meme operateur. Deux conducteurs sur la meme machine ne se chainent pas.
    """
    cols = _colonnes(conn, "production_data")
    if not cols:
        return []
    optionnelles = [c for c in (
        "commentaire", "est_annule", "annule_motif", "annule_par", "annule_le",
        "metrage_reel", "metrage_prevu", "nb_cartons",
        "metrage_total_debut", "metrage_total_fin",
    ) if c in cols]
    champs = ["id", "operateur", "date_operation", "operation", "operation_code",
              "operation_category", "machine", "no_dossier", "client",
              "designation", "quantite_a_traiter", "quantite_traitee"]
    champs = [c for c in champs if c in cols] + optionnelles
    filtre_annule = " AND COALESCE(est_annule, 0) = 0" if "est_annule" in cols else ""
    rows = conn.execute(
        f"""SELECT {', '.join(champs)}
              FROM production_data
             WHERE TRIM(COALESCE(no_dossier, '')) = TRIM(?){filtre_annule}
             ORDER BY operateur, date_operation, id""",
        (no_dossier,),
    ).fetchall()
    return [dict(r) for r in rows]


# Codes qui FERMENT un cycle : apres eux, le dossier ne tourne plus. Valeurs
# par defaut alignees sur le reste du module ; les vraies viennent de config.py
# et sont passees en parametre par les appelants.
CODES_FIN_DEFAUT: Tuple[str, ...] = ("89", "90")


def intervalles(saisies: List[Dict[str, Any]],
                debut: str = "", fin: str = "",
                codes_fin: Sequence[str] = CODES_FIN_DEFAUT) -> List[Dict[str, Any]]:
    """Chaque saisie et le temps qui la separe de la suivante DU MEME OPERATEUR.

    C'est la brique commune au calcul des temps et au trace de la frise : la
    repartition par categorie n'est qu'une somme de ces intervalles, et la
    frise n'est que leur mise en place sur un axe. Les calculer deux fois,
    c'est se donner deux chronologies pour un meme dossier.

    Deux bornes, apprises d'un point de production faux :

    1. Une saisie de FIN de cycle ne dure pas. « 89 - Fin de production » dit
       que le dossier s'arrete la. Le chainer a la saisie suivante du meme
       operateur donnait, sur un dossier qui revient quelques jours plus tard,
       un intervalle de seize heures dans la categorie de la saisie de fin —
       un bloc gris qui mangeait la moitie de la frise et gonflait les temps.
       Un dossier repris plus tard repart par un code de debut, pas par la
       fin du cycle precedent.

    2. `debut`/`fin` bornent la lecture. Sans fenetre on lit la vie entiere du
       dossier — c'est ce que veut sa fiche. Avec une fenetre, chaque
       intervalle est ramene a l'interieur et ceux qui n'y mordent pas
       disparaissent : le point du 31/08 doit parler du 31/08, pas de tout ce
       que le dossier a fait avant et apres.

    `minutes` est la duree RETENUE (bornee) ; `minutes_brutes` la duree reelle,
    et `douteuse` se juge sur elle — une saisie restee ouverte le reste, meme
    ramenee a une journee.
    """
    d_deb, d_fin = _dt(debut), _dt(fin)
    fins = {_txt(c) for c in (codes_fin or ()) if _txt(c)}
    # Calage saisi alors que le dossier avait déjà produit : de la production.
    try:
        from app.services.calage_cloture import calages_en_production
        en_prod = calages_en_production(saisies)
    except Exception:
        en_prod = set()
    out: List[Dict[str, Any]] = []
    par_operateur: Dict[str, List[Dict[str, Any]]] = {}
    for s in saisies:
        par_operateur.setdefault(_txt(s.get("operateur")), []).append(s)

    for _op, lignes in par_operateur.items():
        lignes = sorted(lignes, key=lambda r: (_txt(r.get("date_operation")), r.get("id") or 0))
        for i, ligne in enumerate(lignes):
            if _txt(ligne.get("operation_code")) in fins:
                continue
            debut_iv = _dt(ligne.get("date_operation"))
            suivante = lignes[i + 1] if i + 1 < len(lignes) else None
            fin_iv = _dt(suivante.get("date_operation")) if suivante else None
            if debut_iv is None or fin_iv is None:
                continue
            brutes = (fin_iv - debut_iv).total_seconds() / 60.0
            if brutes <= 0:
                continue
            d0, f0 = debut_iv, fin_iv
            if d_deb is not None and d_fin is not None:
                if fin_iv <= d_deb or debut_iv >= d_fin:
                    continue
                d0 = max(debut_iv, d_deb)
                f0 = min(fin_iv, d_fin)
            minutes = (f0 - d0).total_seconds() / 60.0
            if minutes <= 0:
                continue
            out.append({
                "saisie_id": ligne.get("id"),
                "operateur": _txt(ligne.get("operateur")),
                "machine": _txt(ligne.get("machine")),
                "no_dossier": _txt(ligne.get("no_dossier")),
                "client": _txt(ligne.get("client")),
                "designation": _txt(ligne.get("designation")),
                "debut": d0, "fin": f0, "minutes": minutes,
                "debut_brut": debut_iv, "fin_brut": fin_iv,
                "minutes_brutes": brutes,
                "bornee": minutes < brutes,
                "categorie": "production" if ligne.get("id") in en_prod
                else (_txt(ligne.get("operation_category")).lower() or "autre"),
                "code": _txt(ligne.get("operation_code")),
                "operation": _txt(ligne.get("operation")),
                "douteuse": brutes > ECART_MAX_MIN,
            })
    out.sort(key=lambda i: (i["debut"], i["saisie_id"] or 0))
    return out


def temps_par_categorie(saisies: List[Dict[str, Any]],
                        debut: str = "", fin: str = "",
                        codes_fin: Sequence[str] = CODES_FIN_DEFAUT) -> Dict[str, Any]:
    """Repartition du temps du dossier, par categorie d'operation.

    `minutes` ne plafonne rien, pour rester aligne sur le calcul historique ;
    `minutes_douteuses` isole les ecarts qui depassent ECART_MAX_MIN,
    c'est-a-dire les saisies restees ouvertes d'un jour a l'autre.

    `debut`/`fin` bornent la lecture a une periode : c'est ce qu'attend un
    point de production, qui parle d'une journee et pas de la vie du dossier.
    """
    par_cat: Dict[str, Dict[str, float]] = {}
    par_code: Dict[str, Dict[str, Any]] = {}
    ouvertes: List[Dict[str, Any]] = []

    for iv in intervalles(saisies, debut, fin, codes_fin):
        bloc = par_cat.setdefault(iv["categorie"], {"minutes": 0.0, "minutes_douteuses": 0.0,
                                                    "occurrences": 0.0})
        bloc["minutes"] += iv["minutes"]
        bloc["occurrences"] += 1
        if iv["douteuse"]:
            bloc["minutes_douteuses"] += iv["minutes"]

        detail = par_code.setdefault(iv["code"], {
            "code": iv["code"], "operation": iv["operation"],
            "categorie": iv["categorie"], "minutes": 0.0, "occurrences": 0,
        })
        detail["minutes"] += iv["minutes"]
        detail["occurrences"] += 1

        if iv["douteuse"]:
            ouvertes.append({
                "saisie_id": iv["saisie_id"], "operateur": iv["operateur"],
                "date_operation": iv["debut"].strftime("%Y-%m-%dT%H:%M:%S"),
                "operation": iv["operation"], "code": iv["code"],
                "minutes": iv["minutes"],
            })

    total = sum(b["minutes"] for b in par_cat.values())
    categories = []
    for cat, bloc in par_cat.items():
        categories.append({
            "categorie": cat,
            "label": LIBELLES_CATEGORIES.get(cat, cat.capitalize() if cat else "Autre"),
            "minutes": round(bloc["minutes"], 1),
            "minutes_douteuses": round(bloc["minutes_douteuses"], 1),
            "occurrences": int(bloc["occurrences"]),
            "part_pct": round(bloc["minutes"] / total * 100.0, 1) if total > 0 else 0.0,
        })
    categories.sort(key=lambda c: -c["minutes"])

    codes = sorted(par_code.values(), key=lambda c: -c["minutes"])
    for c in codes:
        c["minutes"] = round(c["minutes"], 1)

    return {
        "total_minutes": round(total, 1),
        "categories": categories,
        "par_code": codes,
        "saisies_ouvertes": sorted(ouvertes, key=lambda o: -o["minutes"]),
    }


def _minutes_de(temps: Dict[str, Any], categorie: str) -> float:
    for c in temps.get("categories", []):
        if c["categorie"] == categorie:
            return float(c["minutes"])
    return 0.0


# ─── Metrage ─────────────────────────────────────────────────────────────────

def _compteur(saisie: Dict[str, Any], *champs: str) -> Optional[float]:
    """Premier compteur machine renseigne parmi `champs`, sinon None.

    L'ordre porte l'histoire du schema : les compteurs vivent dans
    `metrage_total_debut` / `metrage_total_fin` depuis leur introduction,
    `metrage_prevu` / `metrage_reel` restent le repli des lignes anterieures.
    """
    for champ in champs:
        v = saisie.get(champ)
        if v is None:
            continue
        try:
            return float(v)
        except (TypeError, ValueError):
            continue
    return None


def _part_production(ivs: List[Dict[str, Any]], cycle_deb: Optional[datetime],
                     cycle_fin: datetime, borne_deb: datetime,
                     borne_fin: datetime) -> float:
    """Part des minutes de PRODUCTION d'un cycle qui tombe dans la fenetre.

    Les metres sortent pendant la production : la fraction de production faite
    dans la periode est donc la fraction de metres qui lui revient. On lit les
    intervalles NON bornes (`debut_brut` / `fin_brut`) — c'est le cycle entier
    qu'il faut comme denominateur, pas sa partie visible.

    Un cycle sans production pointee retombe sur la regle d'avant : il compte
    en entier pour la periode ou il se cloture. Mieux vaut l'ancien defaut que
    faire disparaitre son metrage.
    """
    total = 0.0
    dedans = 0.0
    for iv in ivs:
        if iv["categorie"] != CAT_PRODUCTION:
            continue
        if iv["debut_brut"] >= cycle_fin:
            continue
        if cycle_deb is not None and iv["fin_brut"] <= cycle_deb:
            continue
        d = max(iv["debut_brut"], cycle_deb) if cycle_deb is not None else iv["debut_brut"]
        f = min(iv["fin_brut"], cycle_fin)
        minutes = (f - d).total_seconds() / 60.0
        if minutes <= 0:
            continue
        total += minutes
        d2, f2 = max(d, borne_deb), min(f, borne_fin)
        if f2 > d2:
            dedans += (f2 - d2).total_seconds() / 60.0

    if total <= 0:
        return 1.0 if borne_deb <= cycle_fin <= borne_fin else 0.0
    return dedans / total


def metrage_dossier(saisies: List[Dict[str, Any]], code_fin: str = "89",
                    code_debut: str = "01", code_annul: str = "90",
                    debut: str = "", fin: str = "") -> Dict[str, Any]:
    """Metrage produit = somme des ecarts de compteur (fin - debut) par cycle.

    Regle reprise TELLE QUELLE de `app/services/dossier_stats.py::_enrich_metrage`,
    qui alimente `produit_series.metrage_m` et la liste des saisies de MyProd.
    La reproduire a l'identique n'est pas du zele : c'est la seule facon que ce
    dossier n'affiche pas ici un metrage different de celui qu'un operateur
    relit ailleurs.

    1. Les compteurs sont dans `metrage_total_debut` / `metrage_total_fin` ;
       `metrage_prevu` / `metrage_reel` ne sont que le repli des lignes
       anterieures. Ne lire que l'ancien couple rend muette toute saisie qui ne
       le remplit plus — metrage a 0 sur un dossier pourtant produit.
    2. Le compteur de debut appartient au DOSSIER, pas a l'operateur : quand
       une equipe prend la suite d'une autre, celle qui cloture n'a pas pose le
       code de debut.
    3. Sans compteur de debut connu, il n'y a pas de metrage — on ne prend pas
       0 pour origine, sinon c'est le compteur machine entier qui sort.
    4. Le code d'annulation borne un cycle comme le code de fin : le temps et
       la matiere ont ete consommes, seule la livraison n'a pas eu lieu. La
       ligne d'annulation porte elle-meme son compteur de debut.
    5. `debut`/`fin` bornent la lecture AU PRORATA. Un cycle a cheval sur la
       fenetre ne verse pas la totalite de ses metres a la periode ou il se
       cloture : il en verse la part correspondant a ses minutes de production
       tombees dedans. La regle precedente — tout au jour de cloture — donnait
       100 % des metres pour une fraction des minutes, puisque les temps, eux,
       sont rognes aux bornes par `temps_par_categorie`. Un dossier demarre a
       19 h et cloture a 6 h le lendemain sortait ainsi a 150 m/min sur un
       point du matin.
    """
    borne_deb, borne_fin = _dt(debut), _dt(fin)
    ordonnees = sorted(saisies, key=lambda r: (_txt(r.get("date_operation")), r.get("id") or 0))
    debuts: List[Tuple[str, float]] = []
    cycles_bruts: List[Tuple[Optional[datetime], datetime, float]] = []
    fins_sans_debut = 0

    for r in ordonnees:
        code = _txt(r.get("operation_code"))
        quand = _txt(r.get("date_operation"))

        if code == code_debut:
            ctr = _compteur(r, "metrage_total_debut", "metrage_prevu")
            if ctr is not None:
                debuts.append((quand, ctr))
            continue

        if code not in (code_fin, code_annul):
            continue

        fin_ctr = _compteur(r, "metrage_total_fin", "metrage_reel")
        if fin_ctr is None:
            continue

        depart = None
        debut_ctr = (_compteur(r, "metrage_total_debut", "metrage_prevu")
                     if code == code_annul else None)
        if debut_ctr is None:
            avant = [(q, c) for q, c in debuts if q <= quand]
            if avant:
                depart, debut_ctr = _dt(avant[-1][0]), avant[-1][1]
        if debut_ctr is None:
            fins_sans_debut += 1
            continue

        cloture = _dt(quand)
        if cloture is None:
            continue
        cycles_bruts.append((depart, cloture, max(0.0, fin_ctr - debut_ctr)))

    # Sans fenetre, la fiche du dossier raconte sa vie entiere : rien a prorater.
    if borne_deb is None or borne_fin is None:
        return {
            "reel": round(sum(m for _d, _f, m in cycles_bruts), 1),
            "fiable": bool(cycles_bruts),
            "cycles": len(cycles_bruts),
            "fins_sans_debut": fins_sans_debut,
        }

    ivs = intervalles(saisies, "", "", tuple(c for c in (code_fin, code_annul) if _txt(c)))
    total = 0.0
    cycles = 0
    for depart, cloture, metres in cycles_bruts:
        part = _part_production(ivs, depart, cloture, borne_deb, borne_fin)
        if part <= 0:
            continue
        total += metres * part
        cycles += 1

    return {
        "reel": round(total, 1),
        "fiable": cycles > 0,
        "cycles": cycles,
        # Une cloture dont le compteur de debut manque : le metrage est
        # incomplet, et l'ecran doit pouvoir le dire.
        "fins_sans_debut": fins_sans_debut,
    }


# ─── Ce qui a ete ecrit ──────────────────────────────────────────────────────

# Reponses qui remplissent le champ sans rien apprendre. Comparees apres
# suppression des espaces, de la ponctuation et des accents : « R.A.S. »,
# « ras », « Néant » et « RAS. » sont la meme reponse.
MENTIONS_VIDES = frozenset({"RAS", "NEANT", "RIEN", "NA", "AUCUN", "AUCUNE", "OK", "-"})


def est_sans_contenu(texte: str) -> bool:
    """Vrai si l'info prod est une formule d'acquittement et non une information."""
    nu = unicodedata.normalize("NFKD", _txt(texte).upper())
    nu = "".join(c for c in nu if not unicodedata.combining(c))
    nu = re.sub(r"[^A-Z0-9]", "", nu)
    return nu in MENTIONS_VIDES or nu == ""


def info_prod(conn, no_dossier: str) -> Optional[Dict[str, Any]]:
    """L'info prod obligatoire a la cloture. « R.A.S. » compte comme une reponse."""
    if not _table_existe(conn, "dossier_info_prod"):
        return None
    row = conn.execute(
        """SELECT no_dossier, ref_produit_norm, texte, auteur,
                  created_at, updated_at, updated_par
             FROM dossier_info_prod
            WHERE TRIM(no_dossier) = TRIM(?)""",
        (no_dossier,),
    ).fetchone()
    if not row:
        return None
    d = dict(row)
    texte = _txt(d.get("texte"))
    d["texte"] = texte
    # « R.A.S. » est une reponse valide, mais ce n'est pas une information :
    # l'ecran doit pouvoir distinguer les deux sans re-parser le texte.
    d["substantiel"] = not est_sans_contenu(texte)
    return d


def commentaires(conn, no_dossier: str, saisies: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Ce que les conducteurs ont ecrit sur ce dossier.

    Deux sources, dans cet ordre de confiance : les saisies vivantes de
    `production_data` (a jour), et a defaut le JSON fige dans
    `produit_series.commentaires` si le dossier a ete materialise et que ses
    saisies ont disparu. Les motifs d'annulation comptent : un dossier annule
    en calage porte une explication qui vaut d'etre lue.
    """
    out: List[Dict[str, Any]] = []
    vus: set = set()

    for s in saisies:
        texte = _txt(s.get("commentaire"))
        if texte:
            cle = (s.get("id"), "commentaire")
            if cle not in vus:
                vus.add(cle)
                out.append({
                    "saisie_id": s.get("id"),
                    "date": _txt(s.get("date_operation")),
                    "operateur": _txt(s.get("operateur")),
                    "operation": _txt(s.get("operation")),
                    "texte": texte,
                    "origine": "commentaire",
                })
        motif = _txt(s.get("annule_motif"))
        if motif:
            cle = (s.get("id"), "annulation")
            if cle not in vus:
                vus.add(cle)
                out.append({
                    "saisie_id": s.get("id"),
                    "date": _txt(s.get("annule_le")) or _txt(s.get("date_operation")),
                    "operateur": _txt(s.get("annule_par")) or _txt(s.get("operateur")),
                    "operation": _txt(s.get("operation")),
                    "texte": motif,
                    "origine": "annulation",
                })

    if not out and _table_existe(conn, "produit_series"):
        row = conn.execute(
            "SELECT commentaires FROM produit_series WHERE TRIM(no_dossier) = TRIM(?)",
            (no_dossier,),
        ).fetchone()
        if row and _txt(row["commentaires"]):
            try:
                for c in json.loads(row["commentaires"]) or []:
                    if _txt(c.get("texte")):
                        out.append({
                            "saisie_id": c.get("saisie_id"),
                            "date": _txt(c.get("date")),
                            "operateur": _txt(c.get("operateur")),
                            "operation": _txt(c.get("operation")),
                            "texte": _txt(c.get("texte")),
                            "origine": _txt(c.get("origine")) or "commentaire",
                        })
            except (ValueError, TypeError):
                pass

    out.sort(key=lambda c: c.get("date") or "")
    return out


def seuils_franchis(conn, no_dossier: str) -> List[Dict[str, Any]]:
    """Seuils d'arret franchis sur ce dossier, avec le mot du conducteur."""
    if not _table_existe(conn, "arret_seuils_franchis"):
        return []
    rows = conn.execute(
        """SELECT id, saisie_id, machine, operation_code, operation, operateur,
                  regle, compteur, duree_saisie_min, duree_cumul_min,
                  commentaire_present, explication_exigee, explication_texte,
                  explication_le, created_at
             FROM arret_seuils_franchis
            WHERE TRIM(COALESCE(no_dossier, '')) = TRIM(?)
            ORDER BY created_at, id""",
        (no_dossier,),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["explication_texte"] = _txt(d.get("explication_texte"))
        d["sans_explication"] = bool(d.get("explication_exigee")) and not d["explication_texte"]
        d["duree_saisie_txt"] = _minutes_txt(d.get("duree_saisie_min"))
        d["duree_cumul_txt"] = _minutes_txt(d.get("duree_cumul_min"))
        out.append(d)
    return out


def non_conformites(conn, no_dossier: str) -> List[Dict[str, Any]]:
    cols = _colonnes(conn, "nc_dossiers")
    if "no_dossier" not in cols:
        return []
    champs = [c for c in ("id", "numero", "titre", "gravite", "statut", "date_nc",
                          "type_nc", "service_concerne") if c in cols]
    rows = conn.execute(
        f"""SELECT {', '.join(champs)} FROM nc_dossiers
             WHERE TRIM(COALESCE(no_dossier, '')) = TRIM(?)
             ORDER BY date_nc DESC, id DESC""",
        (no_dossier,),
    ).fetchall()
    return [dict(r) for r in rows]


# ─── Reperes de la reference ─────────────────────────────────────────────────

def _ref_produit(conn, no_dossier: str) -> Optional[str]:
    for table, champ in (("produit_series", "ref_produit_norm"),
                         ("dossier_info_prod", "ref_produit_norm")):
        if champ not in _colonnes(conn, table):
            continue
        row = conn.execute(
            f"SELECT {champ} FROM {table} WHERE TRIM(no_dossier) = TRIM(?)",
            (no_dossier,),
        ).fetchone()
        if row and _txt(row[champ]):
            return _txt(row[champ])
    return None


def reperes_reference(conn, ref_produit_norm: Optional[str],
                      no_dossier_exclu: str = "",
                      vitesse_max: float = VITESSE_MAX_PLAUSIBLE) -> Dict[str, Any]:
    """Ce que la meme reference a donne les fois precedentes.

    C'est le seul retour qui ait une valeur pour un conducteur : non pas
    « tu as fait 620 m/h », mais « cette reference tourne d'habitude a 700 ».
    La mediane plutot que la moyenne — une serie ratee ne doit pas deplacer
    le repere.

    ATTENTION A LA DEFINITION. `produit_series.vitesse_m_min` est calcule par
    `app/services/dossier_stats.py` comme metrage / (production + arret), et
    non metrage / production. Le repere renvoye ici porte donc la CADENCE,
    arrets inclus, et ne se compare qu'a une cadence calculee de la meme
    facon — jamais a une vitesse de production seule, qui serait toujours
    superieure et ferait passer chaque semaine pour un progres.

    UNITE : metres par MINUTE, sans conversion. C'est l'unite de la machine
    (le conducteur regle une vitesse en m/min), celle de `produit_series`, et
    celle qu'affiche tout le reste de MySifa. Convertir en m/h donnerait un
    nombre exact et illisible a l'atelier.
    """
    vide = {"ref_produit_norm": ref_produit_norm, "series": 0,
            "cadence_mediane_m_min": None, "calage_median_min": None,
            "arret_median_min": None}
    if not ref_produit_norm or not _table_existe(conn, "produit_series"):
        return vide
    cols = _colonnes(conn, "produit_series")
    rows = conn.execute(
        """SELECT no_dossier, vitesse_m_min, temps_calage_min, temps_arret_min,
                  temps_prod_min, metrage_m, date_fin
             FROM produit_series
            WHERE ref_produit_norm = ?
              AND TRIM(COALESCE(no_dossier, '')) <> TRIM(?)
            ORDER BY date_fin DESC""",
        (ref_produit_norm, no_dossier_exclu),
    ).fetchall() if {"vitesse_m_min", "temps_calage_min"} <= cols else []
    if not rows:
        return vide

    # Une serie ne fait repere que si elle a produit assez de matiere, assez
    # longtemps, et a une vitesse possible. `produit_series` porte des lignes
    # ou le metrage est le compteur machine entier (90 351 374 m) et d'autres
    # ou 6 692 m sortent en 1,4 min : une seule suffit a porter la mediane de
    # 62 a 2 421 m/min, et l'ecart affiche a l'atelier ne veut plus rien dire.
    #
    # On ne rejette que ce qu'on peut PROUVER trop petit : une colonne vide dit
    # qu'on ne sait pas, pas que la serie est mauvaise, et jeter les lignes
    # anterieures au remplissage de `metrage_m` viderait le repere de son
    # histoire. Le plafond, lui, s'applique toujours : une vitesse est soit
    # possible, soit pas.
    def _retenue(r: Any) -> bool:
        v = _f(r["vitesse_m_min"])
        if not (0 < v <= vitesse_max):
            return False
        if r["metrage_m"] is not None and _f(r["metrage_m"]) < METRAGE_MIN_CADENCE:
            return False
        if r["temps_prod_min"] is not None or r["temps_arret_min"] is not None:
            if _f(r["temps_prod_min"]) + _f(r["temps_arret_min"]) < MINUTES_MIN_CADENCE:
                return False
        return True

    series = [r for r in rows if _retenue(r)]
    if not series:
        return vide

    cadences = [_f(r["vitesse_m_min"]) for r in series if _f(r["vitesse_m_min"]) > 0]
    calages = [_f(r["temps_calage_min"]) for r in series if _f(r["temps_calage_min"]) > 0]
    arrets = [_f(r["temps_arret_min"]) for r in series if _f(r["temps_arret_min"]) > 0]

    return {
        "ref_produit_norm": ref_produit_norm,
        "series": len(series),
        "cadence_mediane_m_min": mediane(cadences),
        "calage_median_min": mediane(calages),
        "arret_median_min": mediane(arrets),
    }


# ─── Compte-rendu d'un dossier ───────────────────────────────────────────────

def compte_rendu(conn, no_dossier: str, code_fin: str = "89",
                 code_debut: str = "01", code_annul: str = "90",
                 debut: str = "", fin: str = "",
                 vitesse_max: float = VITESSE_MAX_PLAUSIBLE) -> Dict[str, Any]:
    """Tout ce que la production de ce dossier a produit comme information.

    Les codes de debut et de fin arrivent en parametres — ils vivent dans
    `config.py`, pas ici.

    `debut`/`fin` bornent les CHIFFRES a une periode. Sans fenetre, la fiche
    d'un dossier raconte sa vie entiere, ce qui est son role. Avec une fenetre,
    le point de production ne compte que ce qui s'est passe pendant la periode
    analysee : un dossier qui a tourne trois jours n'a pas a verser ses trois
    jours dans le bilan d'un seul. Ce qui a ete ECRIT (info prod, commentaires,
    notes, seuils) reste attache au dossier, pas a la periode : une remontee
    faite la veille se lit encore le lendemain.
    """
    no_dossier = _txt(no_dossier)
    saisies = _saisies(conn, no_dossier)
    if not saisies:
        return {"no_dossier": no_dossier, "existe": False}

    derniere = max(saisies, key=lambda s: _txt(s.get("date_operation")))
    premiere = min(saisies, key=lambda s: _txt(s.get("date_operation")))
    fins = [s for s in saisies if _txt(s.get("operation_code")) == code_fin]

    conducteurs = sorted({_txt(s.get("operateur")) for s in saisies if _txt(s.get("operateur"))})

    codes_fin = tuple(c for c in (code_fin, code_annul) if _txt(c))
    temps = temps_par_categorie(saisies, debut, fin, codes_fin)
    metrage = metrage_dossier(saisies, code_fin, code_debut, code_annul, debut, fin)
    minutes_prod = _minutes_de(temps, CAT_PRODUCTION)
    # m/min partout : unite de la machine et du reste de MySifa.
    vitesse = (metrage["reel"] / minutes_prod) if minutes_prod > 0 and metrage["reel"] > 0 else None
    # Cadence : meme denominateur que `produit_series.vitesse_m_min`
    # (production + arret), seule base comparable au repere historique.
    minutes_cadence = minutes_prod + _minutes_de(temps, CAT_ARRET)
    cadence = (metrage["reel"] / minutes_cadence) if minutes_cadence > 0 and metrage["reel"] > 0 else None
    # Au-dela du plafond machine, le chiffre vient d'une saisie fausse (compteur
    # mal releve, 03 et 89 a la meme minute) : il disparait, l'ecran dit pourquoi.
    vitesse_aberrante = vitesse is not None and vitesse > vitesse_max
    cadence_aberrante = cadence is not None and cadence > vitesse_max
    if vitesse_aberrante:
        vitesse = None
    if cadence_aberrante:
        cadence = None
    # La cadence reste affichee ; c'est son ECART au repere qu'on ne calcule
    # pas sur une serie trop courte — un « +74 % » tire de 4 minutes de
    # production se discute a la machine comme s'il etait vrai.
    cadence_assez = (metrage["reel"] >= METRAGE_MIN_CADENCE
                     and minutes_cadence >= MINUTES_MIN_CADENCE)

    ref = _ref_produit(conn, no_dossier)
    reperes = reperes_reference(conn, ref, no_dossier, vitesse_max=vitesse_max)

    info = info_prod(conn, no_dossier)
    coms = commentaires(conn, no_dossier, saisies)
    seuils = seuils_franchis(conn, no_dossier)
    ncs = non_conformites(conn, no_dossier)
    notes = notes_dossier(conn, no_dossier)

    # Etat de suivi : chaque remontee porte sa cle, son etat de validation et
    # de quoi savoir si son texte se corrige depuis l'ecran.
    etats = _etats_ecrits(conn, no_dossier)

    def _suivi(objet: Dict[str, Any], origine: str, reference: Any,
               modifiable: bool) -> Dict[str, Any]:
        cle = cle_ecrit(origine, reference)
        etat = etats.get(cle, {})
        objet["cle"] = cle
        objet["origine"] = origine
        objet["reference"] = reference
        objet["modifiable"] = modifiable
        objet["valide"] = bool(etat.get("valide"))
        objet["valide_par"] = etat.get("valide_par", "")
        objet["valide_le"] = etat.get("valide_le", "")
        objet["masque"] = bool(etat.get("masque"))
        objet["masque_par"] = etat.get("masque_par", "")
        return objet

    if info:
        _suivi(info, "info_prod", no_dossier, True)
    for c in coms:
        # Un motif d'annulation est la trace d'un geste, pas une remontee que
        # l'on complete apres coup : il se valide, il ne se corrige pas.
        _suivi(c, c.get("origine") or "commentaire", c.get("saisie_id"),
               (c.get("origine") or "commentaire") == "commentaire")
    for sx in seuils:
        _suivi(sx, "arret", sx.get("saisie_id"), True)
        # Meme forme que les autres remontees : l'ecran n'a pas a savoir que
        # celle-ci range son texte sous un autre nom.
        sx["texte"] = sx.get("explication_texte") or ""
    for n in notes:
        _suivi(n, "note", n.get("id"), True)

    # Une reponse n'est pas une remontee de plus : elle appartient a celle
    # qu'elle commente. Ajoutee a la file, elle la noyait ; rangee dessous, elle
    # se lit comme une conversation.
    par_parent: Dict[str, List[Dict[str, Any]]] = {}
    libres: List[Dict[str, Any]] = []
    for n in notes:
        parent = _txt(n.get("cle_ecrit"))
        (par_parent.setdefault(parent, []) if parent else libres).append(n)
    for porteur in ([info] if info else []) + coms + seuils + notes:
        porteur["reponses"] = par_parent.get(porteur.get("cle", ""), [])
    notes = libres

    minutes_calage = _minutes_de(temps, CAT_CALAGE)
    minutes_arret = sum(_minutes_de(temps, c) for c in CATEGORIES_COUTEUSES)

    # Calage et gâche : heures déclarées à la clôture, mètres relevés au
    # compteur, chiffrage du devis. Comme les écrits, ils appartiennent au
    # dossier et non à la période : le temps passé, lui, suit la fenêtre.
    try:
        from app.services import calage_cloture
        calage = calage_cloture.bilan(conn, no_dossier, minutes_calage)
    except Exception:
        calage = None

    cr = {
        "no_dossier": no_dossier,
        "existe": True,
        "identite": {
            "client": _txt(derniere.get("client")) or _txt(premiere.get("client")),
            "designation": _txt(derniere.get("designation")) or _txt(premiere.get("designation")),
            "ref_produit_norm": ref,
            "machine": _txt(derniere.get("machine")),
            "conducteurs": conducteurs,
            "date_debut": _txt(premiere.get("date_operation")),
            "date_fin": _txt(derniere.get("date_operation")),
            "cloture": bool(fins),
            "nb_saisies": len(saisies),
        },
        # Ce que couvrent les chiffres ci-dessous. Vide = la vie du dossier.
        "periode": ({"debut": _txt(debut), "fin": _txt(fin)}
                    if _txt(debut) and _txt(fin) else None),
        "temps": temps,
        "metrage": metrage,
        "vitesse_m_min": round(vitesse, 1) if vitesse else None,
        "cadence_m_min": round(cadence, 1) if cadence else None,
        "vitesse_aberrante": vitesse_aberrante,
        "cadence_aberrante": cadence_aberrante,
        "cadence_assez": cadence_assez,
        "reference": reperes,
        "ecarts": {
            "cadence_pct": (_ecart_pct(cadence, reperes.get("cadence_mediane_m_min"))
                            if cadence_assez else None),
            "calage_pct": _ecart_pct(minutes_calage or None, reperes.get("calage_median_min")),
        },
        "ecrits": {
            "info_prod": info,
            "commentaires": coms,
            "notes": notes,
        },
        "seuils": seuils,
        "non_conformites": ncs,
        "calage": calage,
    }
    cr["frise"] = frise_dossier(conn, no_dossier)
    cr["vigilance"] = _vigilance(cr, minutes_arret)
    return cr


def _vigilance(cr: Dict[str, Any], minutes_arret: float) -> List[Dict[str, str]]:
    """Les points a signaler — factuels, actionnables, jamais nominatifs.

    Une liste vide est un resultat : elle veut dire que le dossier est complet.
    """
    points: List[Dict[str, str]] = []
    ident = cr["identite"]

    if ident["cloture"] and not cr["ecrits"]["info_prod"]:
        points.append({
            "cle": "info_prod_absente",
            "texte": "Dossier cloture sans info prod — la note de cloture n'a pas ete enregistree.",
        })

    sans_expl = [s for s in cr["seuils"] if s.get("sans_explication")]
    if sans_expl:
        points.append({
            "cle": "seuils_sans_explication",
            "texte": (f"{len(sans_expl)} seuil d'arret franchi sans explication"
                      if len(sans_expl) == 1 else
                      f"{len(sans_expl)} seuils d'arret franchis sans explication"),
        })

    ouvertes = cr["temps"].get("saisies_ouvertes") or []
    if ouvertes:
        total = sum(o["minutes"] for o in ouvertes)
        points.append({
            "cle": "saisie_ouverte",
            "texte": (f"{len(ouvertes)} saisie restee ouverte d'un jour a l'autre "
                      f"({_minutes_txt(total)} comptes) — le temps affiche est a prendre avec reserve."
                      if len(ouvertes) == 1 else
                      f"{len(ouvertes)} saisies restees ouvertes d'un jour a l'autre "
                      f"({_minutes_txt(total)} comptes) — le temps affiche est a prendre avec reserve."),
        })

    if ident["cloture"] and not cr["metrage"]["fiable"]:
        points.append({
            "cle": "metrage_non_fiable",
            "texte": ("Metrage non calculable — aucun compteur de debut releve "
                      "(code de debut sans metrage, ou dossier repris sans reprise du compteur)."),
        })
    elif cr["metrage"].get("fins_sans_debut"):
        points.append({
            "cle": "metrage_incomplet",
            "texte": (f"{cr['metrage']['fins_sans_debut']} cloture sans compteur de debut : "
                      "le metrage affiche est incomplet."),
        })

    decl = (cr.get("calage") or {}).get("declaration") or {}
    if decl.get("signalement"):
        points.append({
            "cle": "calage_signale",
            "texte": "Chiffrage signale incoherent a la cloture — « " + decl["signalement"] + " »",
        })
    if decl.get("motifs_non_appliques"):
        points.append({
            "cle": "calage_non_reporte",
            "texte": ("Heures de calage declarees a la cloture non reportees sur les saisies — "
                      + " ".join(decl["motifs_non_appliques"])
                      + " A corriger dans Saisies."),
        })

    total_min = cr["temps"]["total_minutes"]
    if total_min > 0 and minutes_arret / total_min > 0.30:
        points.append({
            "cle": "arrets_eleves",
            "texte": (f"Arrets et attentes : {_minutes_txt(minutes_arret)} sur "
                      f"{_minutes_txt(total_min)}, soit plus de 30 % du temps passe."),
        })

    return points


# ─── Centralisation : les comptes-rendus d'une periode ───────────────────────

def dossiers_clotures(conn, debut: str, fin: str, machine: Any = "",
                      code_fin: str = "89") -> List[str]:
    """Numeros des dossiers ayant au moins une saisie de fin dans la periode.

    `debut` et `fin` sont des chaines '%Y-%m-%dT%H:%M:%S' — meme format que
    `date_operation`, comparaison lexicographique.
    """
    cols = _colonnes(conn, "production_data")
    if not cols:
        return []
    filtre_annule = " AND COALESCE(est_annule, 0) = 0" if "est_annule" in cols else ""
    params: List[Any] = [code_fin, debut, fin]
    filtre_machine = _filtre_machines(machines_demandees(machine), params)
    rows = conn.execute(
        f"""SELECT DISTINCT TRIM(no_dossier) AS no_dossier
              FROM production_data
             WHERE operation_code = ?
               AND date_operation >= ? AND date_operation <= ?
               AND TRIM(COALESCE(no_dossier, '')) <> ''{filtre_annule}{filtre_machine}
             ORDER BY no_dossier""",
        params,
    ).fetchall()
    return [r["no_dossier"] for r in rows]


def resume(cr: Dict[str, Any]) -> Dict[str, Any]:
    """Projection compacte d'un compte-rendu, pour une liste ou un tableau."""
    if not cr.get("existe"):
        return {"no_dossier": cr.get("no_dossier", ""), "existe": False}
    ident = cr["identite"]
    info = cr["ecrits"]["info_prod"]
    return {
        "no_dossier": cr["no_dossier"],
        "existe": True,
        "client": ident["client"],
        "designation": ident["designation"],
        "machine": ident["machine"],
        "ref_produit_norm": ident["ref_produit_norm"],
        "date_fin": ident["date_fin"],
        "cloture": ident["cloture"],
        "conducteurs": ident["conducteurs"],
        "metrage_reel": cr["metrage"]["reel"],
        "vitesse_m_min": cr["vitesse_m_min"],
        "cadence_m_min": cr["cadence_m_min"],
        "vitesse_aberrante": cr.get("vitesse_aberrante", False),
        "cadence_aberrante": cr.get("cadence_aberrante", False),
        "ecart_cadence_pct": cr["ecarts"]["cadence_pct"],
        "minutes_total": cr["temps"]["total_minutes"],
        "info_prod": bool(info),
        "info_prod_substantielle": bool(info and info.get("substantiel")),
        "nb_commentaires": len(cr["ecrits"]["commentaires"]) + len(cr["ecrits"]["notes"]),
        "nb_a_traiter": sum(
            1 for e in ([cr["ecrits"]["info_prod"]] if cr["ecrits"]["info_prod"] else [])
            + cr["ecrits"]["commentaires"] + cr["ecrits"]["notes"] + cr["seuils"]
            if not e.get("valide")),
        "nb_seuils": len(cr["seuils"]),
        "nb_seuils_sans_explication": sum(1 for s in cr["seuils"] if s.get("sans_explication")),
        "nb_nc": len(cr["non_conformites"]),
        "nb_vigilance": len(cr["vigilance"]),
    }


def comptes_rendus_periode(conn, debut: str, fin: str, machine: Any = "",
                           code_fin: str = "89", limite: int = 200,
                           vitesse_max: float = VITESSE_MAX_PLAUSIBLE) -> List[Dict[str, Any]]:
    """Les comptes-rendus d'une periode, en projection compacte."""
    numeros = dossiers_clotures(conn, debut, fin, machine, code_fin)[:max(0, limite)]
    out = []
    for no_d in numeros:
        cr = compte_rendu(conn, no_d, code_fin=code_fin, debut=debut, fin=fin,
                          vitesse_max=vitesse_max)
        if cr.get("existe"):
            out.append(resume(cr))
    out.sort(key=lambda r: r.get("date_fin") or "", reverse=True)
    return out


# ─── Retour a l'atelier ──────────────────────────────────────────────────────

def retour_atelier(conn, machine: Any, debut: str, fin: str,
                   code_fin: str = "89",
                   vitesse_max: float = VITESSE_MAX_PLAUSIBLE) -> Dict[str, Any]:
    """Ce qu'on rend aux conducteurs d'une machine, pour une semaine.

    Trois regles de conception, qui expliquent ce qui n'y figure pas :

    1. Par machine, jamais par personne. La completude d'une saisie mesure
       l'ergonomie de l'outil et la charge de l'equipe autant que le conducteur.
       Un classement nominatif transformerait un probleme de moyens en
       palmares, et ce n'est pas ce qu'on cherche a obtenir.
    2. Le repere est la reference, pas la moyenne d'atelier. « Cette reference
       tourne d'habitude a 700 m/h » se discute a la machine ; « tu es en
       dessous de la moyenne » ne se discute pas.
    3. Ce que les conducteurs ont ecrit leur revient. C'est la contrepartie de
       l'info prod obligatoire a la cloture : si le texte ne redescend jamais,
       il devient une formalite et se remplit en « R.A.S. ».
    """
    numeros = dossiers_clotures(conn, debut, fin, machine, code_fin)
    # La periode descend jusqu'au calcul : sans elle, chaque dossier versait sa
    # vie entiere dans le bilan d'une journee. Un point du 31/08 affichait
    # 28 h d'activite sur une machine dont la journee en compte 15.
    crs = [compte_rendu(conn, n, code_fin=code_fin, debut=debut, fin=fin,
                        vitesse_max=vitesse_max)
           for n in numeros]
    crs = [c for c in crs if c.get("existe")]

    minutes_prod = sum(_minutes_de(c["temps"], CAT_PRODUCTION) for c in crs)
    minutes_calage = sum(_minutes_de(c["temps"], CAT_CALAGE) for c in crs)
    minutes_arret = sum(sum(_minutes_de(c["temps"], k) for k in CATEGORIES_COUTEUSES) for c in crs)
    minutes_total = sum(c["temps"]["total_minutes"] for c in crs)
    metrage = sum(c["metrage"]["reel"] for c in crs)
    # La vitesse de la periode ne compte que les dossiers dont la vitesse est
    # possible : un seul compteur faux suffirait a la porter a 900 m/min.
    sains = [c for c in crs if not c.get("vitesse_aberrante")]
    vit_min = sum(_minutes_de(c["temps"], CAT_PRODUCTION) for c in sains)
    vit_m = sum(c["metrage"]["reel"] for c in sains)
    vitesse_periode = (vit_m / vit_min) if vit_min > 0 else None
    if vitesse_periode is not None and vitesse_periode > vitesse_max:
        vitesse_periode = None
    # Gâche de calage : seuls les dossiers dont le compteur a été relevé en fin
    # de calage comptent, et l'écran dit combien ils sont sur le total.
    gaches = [((c.get("calage") or {}).get("gache") or {}).get("metres") for c in crs]
    gaches = [g for g in gaches if g is not None]

    conducteurs = sorted({n for c in crs for n in c["identite"]["conducteurs"]})

    # References produites, avec l'ecart au repere historique.
    refs: List[Dict[str, Any]] = []
    for c in crs:
        if c["cadence_m_min"] is None and not c.get("cadence_aberrante"):
            continue
        refs.append({
            "cadence_assez": bool(c.get("cadence_assez", True)),
            "no_dossier": c["no_dossier"],
            "client": c["identite"]["client"],
            "ref_produit_norm": c["identite"]["ref_produit_norm"],
            "designation": c["identite"]["designation"],
            "metrage": c["metrage"]["reel"],
            "vitesse_m_min": c["vitesse_m_min"],
            "cadence_m_min": c["cadence_m_min"],
            "vitesse_aberrante": c.get("vitesse_aberrante", False),
            "cadence_aberrante": c.get("cadence_aberrante", False),
            "cadence_reference_m_min": c["reference"].get("cadence_mediane_m_min"),
            "series_passees": c["reference"].get("series", 0),
            "ecart_pct": c["ecarts"]["cadence_pct"],
        })
    refs.sort(key=lambda r: -(r["metrage"] or 0))

    # Ce qui a coute du temps, par code, tous dossiers confondus.
    par_code: Dict[str, Dict[str, Any]] = {}
    for c in crs:
        for code in c["temps"]["par_code"]:
            if code["categorie"] not in CATEGORIES_COUTEUSES:
                continue
            agg = par_code.setdefault(code["code"], {
                "code": code["code"], "operation": code["operation"],
                "categorie": code["categorie"], "minutes": 0.0, "occurrences": 0,
                "dossiers": 0,
            })
            agg["minutes"] += code["minutes"]
            agg["occurrences"] += code["occurrences"]
            agg["dossiers"] += 1
    couteux = sorted(par_code.values(), key=lambda a: -a["minutes"])[:5]
    for a in couteux:
        a["minutes"] = round(a["minutes"], 1)
        a["minutes_txt"] = _minutes_txt(a["minutes"])

    # Ce que les conducteurs ont ecrit cette semaine.
    ecrits: List[Dict[str, Any]] = []

    def _porter(source: Dict[str, Any], no_d: str, texte: str, auteur: str,
                date: str, operation: str = "") -> None:
        ecrits.append({
            "no_dossier": no_d, "texte": texte, "auteur": auteur, "date": date,
            "operation": operation,
            "origine": source.get("origine", ""), "cle": source.get("cle", ""),
            "reference": source.get("reference"),
            "modifiable": bool(source.get("modifiable")),
            "valide": bool(source.get("valide")),
            "valide_par": source.get("valide_par", ""),
            "valide_le": source.get("valide_le", ""),
            "masque": bool(source.get("masque")),
            "masque_par": source.get("masque_par", ""),
            "reponses": source.get("reponses") or [],
        })

    for c in crs:
        no_d = c["no_dossier"]
        info = c["ecrits"]["info_prod"]
        if info and info.get("substantiel"):
            _porter(info, no_d, info["texte"], _txt(info.get("auteur")),
                    _txt(info.get("updated_at") or info.get("created_at")))
        for sx in c["seuils"]:
            if sx.get("explication_texte"):
                _porter(sx, no_d, sx["explication_texte"], _txt(sx.get("operateur")),
                        _txt(sx.get("created_at")), _txt(sx.get("operation")))
        for cm in c["ecrits"]["commentaires"]:
            _porter(cm, no_d, cm["texte"], cm["operateur"], cm["date"],
                    cm.get("operation", ""))
        for n in c["ecrits"]["notes"]:
            _porter(n, no_d, n["texte"], _txt(n.get("auteur")),
                    _txt(n.get("updated_at") or n.get("created_at")))
    ecrits.sort(key=lambda e: e.get("date") or "")
    # Les remontees hors sujet quittent la liste principale sans disparaitre.
    ecrits_masques = [e for e in ecrits if e.get("masque")]
    ecrits = [e for e in ecrits if not e.get("masque")]

    # Vigilance agregee — les memes cles, comptees, jamais rattachees a un nom.
    compte_vigilance: Dict[str, int] = {}
    for c in crs:
        for v in c["vigilance"]:
            compte_vigilance[v["cle"]] = compte_vigilance.get(v["cle"], 0) + 1

    demandees = machines_demandees(machine)
    return {
        # `machine` reste une chaine pour l'affichage ; `machines` porte la
        # demande exacte, qui peut viser plusieurs machines a la fois.
        "machine": " · ".join(demandees),
        "machines": demandees,
        "toutes_machines": not demandees,
        "machines_couvertes": sorted({c["identite"]["machine"] for c in crs
                                      if c["identite"].get("machine")}),
        "periode": {"debut": debut, "fin": fin},
        "dossiers": len(crs),
        "conducteurs": conducteurs,
        "production": {
            "minutes_production": round(minutes_prod, 1),
            "minutes_calage": round(minutes_calage, 1),
            "minutes_arret": round(minutes_arret, 1),
            "minutes_total": round(minutes_total, 1),
            "metrage": round(metrage, 1),
            "vitesse_m_min": round(vitesse_periode, 1) if vitesse_periode else None,
            "vitesse_aberrante": vitesse_periode is None and any(
                c.get("vitesse_aberrante") for c in crs),
            "dossiers_vitesse_aberrante": len(crs) - len(sains),
            "part_arret_pct": round(minutes_arret / minutes_total * 100.0, 1) if minutes_total > 0 else 0.0,
            "gache_calage_m": round(sum(gaches), 1) if gaches else None,
            "dossiers_avec_gache": len(gaches),
        },
        "references": refs,
        "arrets_couteux": couteux,
        "saisies": saisies_periode(conn, machine, debut, fin, code_fin),
        "ecrits": ecrits,
        "ecrits_masques": ecrits_masques,
        "vigilance": compte_vigilance,
        "nb_nc": sum(len(c["non_conformites"]) for c in crs),
    }


# Machine Repiquage : les codes de debut et de fin de production n'y ont plus
# de sens et sont masques partout ailleurs (app/routers/saisies.py). La liste
# des saisies d'un point de production doit dire la meme chose que l'onglet
# Saisies, sinon on compare deux verites.
def _repiquage_masque(conn) -> str:
    # Postes de type « repiquage » (machines.type) ; base sans la colonne : nom.
    return ("NOT (operation_code IN ('01','89','86','87') AND "
            + _mtype.sql_nom_repiquage(conn, "machine") + ")")


def saisies_periode(conn, machine: Any, debut: str, fin: str,
                    code_fin: str = "89", code_annul: str = "90",
                    limite: int = 400) -> List[Dict[str, Any]]:
    """Les saisies de production de la periode, dans l'ordre, avec leur duree.

    UNIQUEMENT `production_data` : ni les mouvements de stock, ni les
    validations d'alerte que `/api/saisies` fusionne dans sa liste. Un point de
    production regarde ce que la machine a fait, pas ce qui a transite par le
    magasin.

    La duree d'une saisie est l'ecart avec la suivante DU MEME OPERATEUR sur la
    machine — la meme regle que partout ailleurs, calculee par `intervalles`.
    Les voisines d'un jour avant et d'un jour apres sont donc lues elles aussi :
    sans la suivante, la derniere saisie de la periode n'aurait pas de duree.
    """
    cols = _colonnes(conn, "production_data")
    if not cols:
        return []
    d_deb, d_fin = _dt(debut), _dt(fin)
    if d_deb is None or d_fin is None:
        return []
    marge_deb = (d_deb - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S")
    marge_fin = (d_fin + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S")

    filtre_annule = " AND COALESCE(est_annule, 0) = 0" if "est_annule" in cols else ""
    params: List[Any] = [marge_deb, marge_fin]
    filtre_machine = _filtre_machines(machines_demandees(machine), params)
    optionnelles = [c for c in ("commentaire", "est_annule") if c in cols]
    champs = [c for c in ("id", "operateur", "date_operation", "operation",
                          "operation_code", "operation_category", "machine",
                          "no_dossier", "client") if c in cols] + optionnelles
    rows = conn.execute(
        f"""SELECT {', '.join(champs)}
              FROM production_data
             WHERE date_operation >= ? AND date_operation <= ?
               AND {_repiquage_masque(conn)}{filtre_annule}{filtre_machine}
             ORDER BY date_operation, id""",
        params,
    ).fetchall()
    lignes = [dict(r) for r in rows]
    if not lignes:
        return []

    codes_fin = tuple(c for c in (code_fin, code_annul) if _txt(c))
    duree = {iv["saisie_id"]: iv for iv in intervalles(lignes, debut, fin, codes_fin)}

    # La reference produit ne vit pas dans `production_data` : elle se lit par
    # dossier. Un seul passage par dossier distinct, pas un par ligne.
    refs: Dict[str, str] = {}
    for no_d in {_txt(r.get("no_dossier")) for r in lignes if _txt(r.get("no_dossier"))}:
        refs[no_d] = _ref_produit(conn, no_d) or ""

    out: List[Dict[str, Any]] = []
    for r in lignes:
        quand = _txt(r.get("date_operation"))
        if not (debut <= quand <= fin):
            continue                      # voisine lue pour la duree seulement
        cat = _txt(r.get("operation_category")).lower() or "autre"
        iv = duree.get(r.get("id"))
        out.append({
            "id": r.get("id"),
            "date_operation": quand,
            "heure": quand[11:16],
            "operateur": _txt(r.get("operateur")),
            "operation": _txt(r.get("operation")),
            "code": _txt(r.get("operation_code")),
            "categorie": cat,
            "statut": statut_saisie(cat),
            "label": LIBELLES_CATEGORIES.get(cat, cat.capitalize() or "Autre"),
            "machine": _txt(r.get("machine")),
            "no_dossier": _txt(r.get("no_dossier")),
            "client": _txt(r.get("client")),
            "ref_produit_norm": refs.get(_txt(r.get("no_dossier")), ""),
            "commentaire": _txt(r.get("commentaire")),
            "minutes": round(iv["minutes"], 1) if iv else None,
            "minutes_txt": _minutes_txt(iv["minutes"]) if iv else "—",
            "bornee": bool(iv and iv.get("bornee")),
        })
    # Trop de lignes tuent la lecture : on garde les plus recentes, et l'ecran
    # dit combien il en manque.
    if len(out) > limite:
        out = out[-limite:]
    return out


def postes_hors_production(conn) -> List[str]:
    """Postes marques « hors production » dans Parametres -> Machines.

    Un atelier de repiquage n'a ni cycle ni compteur : ses chiffres n'ont pas
    le meme sens que ceux d'une machine de production. La propriete vit en
    base, jamais dans le code — un autre poste pourra la porter demain, et le
    repiquage pourra la perdre le jour ou il aura un vrai cycle.
    """
    if "hors_production" not in _colonnes(conn, "machines"):
        return []
    rows = conn.execute(
        "SELECT TRIM(nom) AS nom FROM machines "
        " WHERE COALESCE(hors_production, 0) = 1 AND TRIM(COALESCE(nom,'')) <> ''"
        " ORDER BY nom"
    ).fetchall()
    return [r["nom"] for r in rows]


def machines_periode(conn, debut: str, fin: str, code_fin: str = "89") -> List[str]:
    """Machines ayant TRAVAILLE sur la periode, cloture ou non.

    Le critere etait « a cloture au moins un dossier » — donc une saisie de
    code `code_fin`. Un poste qui n'en pose pas, comme le repiquage ou une
    machine dont le dossier court encore, n'apparaissait alors pas dans le
    selecteur alors que la frise, elle, lui donnait une ligne. On proposait un
    filtre incapable de nommer ce qu'on affichait.

    `code_fin` reste dans la signature : les appelants le passent, et le
    retirer casserait leur appel pour rien.
    """
    cols = _colonnes(conn, "production_data")
    if not cols:
        return []
    filtre_annule = " AND COALESCE(est_annule, 0) = 0" if "est_annule" in cols else ""
    rows = conn.execute(
        f"""SELECT DISTINCT TRIM(machine) AS machine
              FROM production_data
             WHERE date_operation >= ? AND date_operation <= ?
               AND TRIM(COALESCE(machine, '')) <> ''{filtre_annule}
             ORDER BY machine""",
        (debut, fin),
    ).fetchall()
    return [r["machine"] for r in rows]


# ─── Recherche libre ─────────────────────────────────────────────────────────

def rechercher_dossiers(conn, terme: str, limite: int = 20,
                        code_fin: str = "89") -> List[Dict[str, Any]]:
    """Dossiers portant des saisies, cherches sur numero, client ou designation.

    La liste d'une periode ne montre que les dossiers CLOTURES pendant cette
    periode. Or un compte-rendu se consulte aussi sur un dossier encore en
    cours, ou clos il y a trois mois — c'est meme la le plus utile, quand on
    reprend une reference. Cette recherche ouvre donc `compte_rendu` sur
    n'importe quel dossier ayant au moins une saisie, sans condition de date
    ni de cloture.
    """
    terme = _txt(terme)
    if len(terme) < 2:
        return []
    cols = _colonnes(conn, "production_data")
    if not cols:
        return []
    filtre_annule = " AND COALESCE(est_annule, 0) = 0" if "est_annule" in cols else ""
    like = f"%{terme}%"
    prefixe = f"{terme}%"
    n = max(1, min(int(limite), 100))

    rows = conn.execute(
        f"""SELECT TRIM(no_dossier) AS no_dossier,
                   MAX(client)      AS client,
                   MAX(designation) AS designation,
                   MAX(machine)     AS machine,
                   MAX(date_operation) AS derniere_saisie,
                   MIN(date_operation) AS premiere_saisie,
                   COUNT(*)         AS nb_saisies,
                   MAX(CASE WHEN operation_code = ? THEN 1 ELSE 0 END) AS cloture
              FROM production_data
             WHERE TRIM(COALESCE(no_dossier, '')) <> ''{filtre_annule}
               AND (LOWER(COALESCE(no_dossier, ''))  LIKE LOWER(?)
                 OR LOWER(COALESCE(client, ''))      LIKE LOWER(?)
                 OR LOWER(COALESCE(designation, '')) LIKE LOWER(?))
             GROUP BY TRIM(no_dossier)
             ORDER BY CASE WHEN LOWER(TRIM(no_dossier)) LIKE LOWER(?) THEN 0 ELSE 1 END,
                      derniere_saisie DESC
             LIMIT ?""",
        (code_fin, like, like, like, prefixe, n),
    ).fetchall()

    return [{
        "no_dossier": r["no_dossier"],
        "client": _txt(r["client"]),
        "designation": _txt(r["designation"]),
        "machine": _txt(r["machine"]),
        "derniere_saisie": _txt(r["derniere_saisie"]),
        "premiere_saisie": _txt(r["premiere_saisie"]),
        "nb_saisies": int(r["nb_saisies"] or 0),
        "cloture": bool(r["cloture"]),
    } for r in rows]


# ─── Suivi des remontees : validation, notes ─────────────────────────────────
#
# Une remontee vient de trois tables differentes (commentaire de saisie, info
# prod, explication d'arret) plus les notes ajoutees ici. Une CLE stable les
# reconcilie, pour qu'un seul mecanisme de suivi les couvre toutes.
# Voir app/core/migrations/2026_08_28_retour_prod_suivi.py.

def cle_ecrit(origine: str, reference: Any) -> str:
    prefixe = {
        "commentaire": "saisie", "annulation": "saisie",
        "info_prod": "infoprod", "arret": "seuil", "note": "note",
    }.get(_txt(origine), _txt(origine) or "ecrit")
    return f"{prefixe}:{_txt(reference)}"


def _etats_ecrits(conn, no_dossier: str) -> Dict[str, Dict[str, Any]]:
    cols = _colonnes(conn, "retour_prod_ecrits")
    if not cols:
        return {}
    masque = "masque" in cols
    champs = "cle, valide, valide_par, valide_le" + (", masque, masque_par" if masque else "")
    rows = conn.execute(
        f"""SELECT {champs} FROM retour_prod_ecrits
             WHERE TRIM(COALESCE(no_dossier,'')) = TRIM(?)""",
        (no_dossier,),
    ).fetchall()
    return {r["cle"]: {
        "valide": bool(r["valide"]), "valide_par": _txt(r["valide_par"]),
        "valide_le": _txt(r["valide_le"]),
        "masque": bool(r["masque"]) if masque else False,
        "masque_par": _txt(r["masque_par"]) if masque else "",
    } for r in rows}


def masquer_ecrit(conn, cle: str, no_dossier: str, masque: bool, par: str) -> Dict[str, Any]:
    """Sort une remontee de la liste principale, sans rien effacer.

    Masquer n'est pas valider : une remontee masquee n'a pas ete traitee, elle
    n'avait rien a traiter. Confondre les deux ferait passer « 10h » pour un
    probleme resolu.
    """
    cols = _colonnes(conn, "retour_prod_ecrits")
    if "masque" not in cols:
        return {}
    maintenant = datetime.now().isoformat(timespec="seconds")
    conn.execute(
        """INSERT INTO retour_prod_ecrits (cle, no_dossier, masque, masque_par, masque_le)
           VALUES (?,?,?,?,?)
           ON CONFLICT(cle) DO UPDATE SET
             no_dossier=excluded.no_dossier, masque=excluded.masque,
             masque_par=excluded.masque_par, masque_le=excluded.masque_le""",
        (_txt(cle), _txt(no_dossier), 1 if masque else 0,
         _txt(par) if masque else "", maintenant if masque else ""),
    )
    conn.commit()
    return {"cle": _txt(cle), "masque": bool(masque),
            "masque_par": _txt(par) if masque else ""}


def valider_ecrit(conn, cle: str, no_dossier: str, valide: bool, par: str) -> Dict[str, Any]:
    """Marque une remontee comme traitee, ou revient dessus.

    Une remontee validee reste affichee : la valider ne l'efface pas, elle dit
    seulement que quelqu'un l'a prise. Ce qui disparait de l'ecran n'est jamais
    relu, et une remontee non traitee doit rester sous les yeux.
    """
    if not _table_existe(conn, "retour_prod_ecrits"):
        return {}
    maintenant = datetime.now().isoformat(timespec="seconds")
    conn.execute(
        """INSERT INTO retour_prod_ecrits (cle, no_dossier, valide, valide_par, valide_le)
           VALUES (?,?,?,?,?)
           ON CONFLICT(cle) DO UPDATE SET
             no_dossier=excluded.no_dossier, valide=excluded.valide,
             valide_par=excluded.valide_par, valide_le=excluded.valide_le""",
        (_txt(cle), _txt(no_dossier), 1 if valide else 0,
         _txt(par) if valide else "", maintenant if valide else ""),
    )
    conn.commit()
    return {"cle": _txt(cle), "valide": bool(valide),
            "valide_par": _txt(par) if valide else "",
            "valide_le": maintenant if valide else ""}


def notes_dossier(conn, no_dossier: str) -> List[Dict[str, Any]]:
    if not _table_existe(conn, "retour_prod_notes"):
        return []
    rows = conn.execute(
        """SELECT id, no_dossier, cle_ecrit, texte, auteur, created_at, updated_at, updated_par
             FROM retour_prod_notes
            WHERE TRIM(no_dossier) = TRIM(?)
            ORDER BY created_at, id""",
        (no_dossier,),
    ).fetchall()
    return [dict(r) for r in rows]


def ajouter_note(conn, no_dossier: str, texte: str, auteur: str,
                 cle_reponse: str = "") -> Optional[Dict[str, Any]]:
    """Note ajoutee depuis la feuille. `cle_reponse` la rattache a une remontee."""
    texte = _txt(texte)
    if not texte or not _table_existe(conn, "retour_prod_notes"):
        return None
    cur = conn.execute(
        """INSERT INTO retour_prod_notes (no_dossier, cle_ecrit, texte, auteur, created_at)
           VALUES (?,?,?,?,?)""",
        (_txt(no_dossier), _txt(cle_reponse) or None, texte, _txt(auteur),
         datetime.now().isoformat(timespec="seconds")),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM retour_prod_notes WHERE id=?", (cur.lastrowid,)).fetchone()
    return dict(row) if row else None


def modifier_note(conn, note_id: int, texte: str, auteur: str) -> Optional[Dict[str, Any]]:
    """Corrige une note. Un texte vide la supprime — une note vide n'est pas une note."""
    if not _table_existe(conn, "retour_prod_notes"):
        return None
    texte = _txt(texte)
    if not texte:
        conn.execute("DELETE FROM retour_prod_notes WHERE id=?", (int(note_id),))
        conn.commit()
        return None
    conn.execute(
        """UPDATE retour_prod_notes SET texte=?, updated_at=?, updated_par=? WHERE id=?""",
        (texte, datetime.now().isoformat(timespec="seconds"), _txt(auteur), int(note_id)),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM retour_prod_notes WHERE id=?", (int(note_id),)).fetchone()
    return dict(row) if row else None


def modifier_commentaire_saisie(conn, saisie_id: int, texte: str) -> bool:
    """Corrige le commentaire porte par une saisie de production.

    On ne touche pas au motif d'annulation : c'est la trace d'un geste, pas une
    remontee que l'on complete apres coup.
    """
    if "commentaire" not in _colonnes(conn, "production_data"):
        return False
    cur = conn.execute(
        "UPDATE production_data SET commentaire=? WHERE id=?",
        (_txt(texte) or None, int(saisie_id)),
    )
    conn.commit()
    return bool(cur.rowcount)


# ─── Dernier jour travaille ──────────────────────────────────────────────────

def dernier_jour_saisi(conn, avant: str = "") -> Optional[str]:
    """Dernier jour (AAAA-MM-JJ) portant au moins une saisie, jusqu'a `avant` inclus.

    « Hier » est un mauvais repere dans un atelier qui ne tourne pas sept jours
    sur sept : un lundi matin, il designe un dimanche vide. Ce qu'on veut voir
    en ouvrant l'ecran, c'est la derniere journee REELLEMENT travaillee —
    vendredi, ou samedi si l'equipe est venue.

    Le calcul ne peut pas se faire dans le navigateur : lui seul sait quel jour
    on est, mais pas ou se trouve la derniere saisie.

    `avant` vide vaut la veille : on ne remonte jamais la journee en cours, meme
    si quelqu'un a deja pointe ce matin.
    """
    cols = _colonnes(conn, "production_data")
    if not cols:
        return None
    if not _txt(avant):
        avant = (date.today() - timedelta(days=1)).isoformat()
    borne = _txt(avant)[:10] + "T23:59:59"
    filtre_annule = " AND COALESCE(est_annule, 0) = 0" if "est_annule" in cols else ""
    row = conn.execute(
        f"""SELECT SUBSTR(date_operation, 1, 10) AS jour
              FROM production_data
             WHERE date_operation <= ?
               AND TRIM(COALESCE(date_operation, '')) <> ''{filtre_annule}
             ORDER BY date_operation DESC
             LIMIT 1""",
        (borne,),
    ).fetchone()
    return _txt(row["jour"]) if row and _txt(row["jour"]) else None


# ─── Presence aux machines (pointages 86/87) ────────────────────
#
# Les saisies d'arrivee et de depart ne portent PAS de numero de dossier. Toute
# lecture par dossier les rate, et c'est exactement pour cela que la frise
# pouvait tracer un rectangle continu du vendredi soir au lundi matin : rien
# dans les saisies du dossier ne disait que la machine etait restee seule.

CODE_ARRIVEE_DEFAUT = "86"
CODE_DEPART_DEFAUT = "87"

# Un trou de presence plus court que ce seuil ne coupe pas un slot. Entre deux
# conducteurs qui se relaient il s'ecoule une poignee de secondes, et une pause
# ne veut pas dire que le dossier a quitte la machine. Au-dela — une nuit, un
# week-end — la machine est vraiment restee seule : un rectangle continu y
# ferait croire qu'elle a tourne. Le detail des relais reste visible dans la
# bande de presence, qui elle ne recolle rien.
TROU_PRESENCE_MIN = 60.0


def _ajout_presence(out: Dict[str, List[Dict[str, Any]]], machine: str,
                    operateur: str, debut: datetime, fin: datetime,
                    ouverte: bool, d_deb: datetime, d_fin: datetime) -> None:
    """Range une plage de presence, ramenee a la periode regardee."""
    d0, f0 = max(debut, d_deb), min(fin, d_fin)
    if f0 <= d0:
        return
    out.setdefault(machine, []).append({
        "operateur": operateur, "debut": d0, "fin": f0,
        "ouverte": bool(ouverte), "bornee": (d0 > debut or f0 < fin),
    })


def presences_machines(conn, debut: str, fin: str, machine: Any = "",
                       code_arrivee: str = CODE_ARRIVEE_DEFAUT,
                       code_depart: str = CODE_DEPART_DEFAUT
                       ) -> Dict[str, List[Dict[str, Any]]]:
    """Qui etait a quelle machine, et de quand a quand, d'apres les 86/87.

    Une arrivee sans depart ne court pas jusqu'a maintenant : elle se ferme sur
    la DERNIERE trace de l'operateur sur cette machine. Un conducteur qui
    oublie de pointer sa sortie le vendredi ne doit pas occuper le week-end —
    c'est le defaut qu'on vient corriger, pas un defaut a reintroduire par
    l'autre bout. Ces plages-la sortent marquees `ouverte`.
    """
    d_deb, d_fin = _dt(debut), _dt(fin)
    if d_deb is None or d_fin is None or d_fin <= d_deb:
        return {}
    cols = _colonnes(conn, "production_data")
    if not cols:
        return {}
    filtre_annule = " AND COALESCE(est_annule, 0) = 0" if "est_annule" in cols else ""
    # Une equipe qui embauche avant minuit pointe son arrivee la veille : sans
    # ce recul d'une journee, sa presence commencerait au premier tic de la
    # periode et la nuit passerait pour un trou.
    depuis = (d_deb - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S")
    params: List[Any] = [depuis, fin]
    filtre_machine = _filtre_machines(machines_demandees(machine), params)
    rows = conn.execute(
        f"""SELECT TRIM(COALESCE(machine, '')) AS machine,
                   TRIM(COALESCE(operateur, '')) AS operateur,
                   date_operation, operation_code, id
              FROM production_data
             WHERE date_operation >= ? AND date_operation <= ?
               AND TRIM(COALESCE(machine, '')) <> ''{filtre_annule}{filtre_machine}
             ORDER BY machine, operateur, date_operation, id""",
        params,
    ).fetchall()

    arrivee, depart = _txt(code_arrivee), _txt(code_depart)
    par_cle: Dict[Tuple[str, str], List[Any]] = {}
    for r in rows:
        par_cle.setdefault((r["machine"], _txt(r["operateur"])), []).append(r)

    out: Dict[str, List[Dict[str, Any]]] = {}
    for (mach, op), lignes in par_cle.items():
        ouverture: Optional[datetime] = None
        derniere: Optional[datetime] = None
        for r in lignes:
            quand = _dt(r["date_operation"])
            if quand is None:
                continue
            code = _txt(r["operation_code"])
            if code == depart:
                if ouverture is not None:
                    _ajout_presence(out, mach, op, ouverture, quand, False, d_deb, d_fin)
                    ouverture = None
            elif code == arrivee:
                if ouverture is not None:
                    # Arrivee sur arrivee : la precedente n'a jamais ete fermee.
                    _ajout_presence(out, mach, op, ouverture, derniere or ouverture,
                                    True, d_deb, d_fin)
                ouverture = quand
            derniere = quand
        if ouverture is not None:
            _ajout_presence(out, mach, op, ouverture, derniere or ouverture,
                            True, d_deb, d_fin)

    for m in out:
        out[m].sort(key=lambda p: (p["debut"], p["fin"]))
    return out


def _plages_presence(presences: List[Dict[str, Any]],
                     tolerance_min: float = TROU_PRESENCE_MIN
                     ) -> List[Tuple[datetime, datetime]]:
    """Les plages ou QUELQU'UN etait la, les trous courts recolles.

    C'est l'union des presences individuelles : deux conducteurs qui se
    relaient font une seule plage, et c'est bien ce qu'on veut — la machine
    n'est pas restee seule entre les deux.
    """
    plages: List[List[datetime]] = []
    for p in sorted(presences, key=lambda x: x["debut"]):
        if plages and (p["debut"] - plages[-1][1]).total_seconds() / 60.0 <= tolerance_min:
            if p["fin"] > plages[-1][1]:
                plages[-1][1] = p["fin"]
        else:
            plages.append([p["debut"], p["fin"]])
    return [(a, b) for a, b in plages if b > a]


# ─── Frise de production ─────────────────────────────────────────────────────
#
# Meme allure que le planning, mais posee sur de VRAIES dates : le planning
# range des creneaux par sequence dans la semaine avec une largeur tiree du
# prevu (`planning_entries.duree_heures`), la frise pose ce qui s'est reellement
# passe, d'apres les saisies.
#
# L'axe ne montre que les plages travaillees : une journee d'atelier tient dans
# huit heures, et un axe minuit-minuit noierait les slots sous deux tiers de
# vide. Les nuits et les jours chomes sont replies en un trait.
#
# Les positions sont calculees ici, en pourcentage : l'ecran n'a qu'a poser des
# rectangles. Une geometrie calculee dans le navigateur serait invisible aux
# tests, et c'est precisement le genre de calcul qui derape en silence.

_JOURS_COURTS = ("Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim")


def _bornes_jour(quand: datetime) -> Tuple[datetime, datetime]:
    debut = quand.replace(hour=0, minute=0, second=0, microsecond=0)
    return debut, debut + timedelta(days=1)


def _axe_ouvre(intervalles_periode: List[Dict[str, Any]],
               debut: datetime, fin: datetime) -> List[Dict[str, Any]]:
    """Une plage par journee travaillee, large a proportion de sa duree reelle.

    Une journee sans aucune saisie n'a pas de plage : elle se replie. Deux
    journees de longueurs differentes gardent des largeurs differentes — sans
    quoi une demi-journee et une journee de douze heures se ressembleraient.

    Les saisies restees ouvertes d'un jour a l'autre ne definissent PAS l'axe :
    une ligne oubliee un soir couvrirait la nuit entiere et deplierait ce qu'on
    cherche justement a replier. Elles restent dessinees dans leur slot — c'est
    l'axe qu'elles ne commandent pas. Faute de mieux, on retombe dessus.
    """
    fiables = [iv for iv in intervalles_periode if not iv.get("douteuse")]
    retenus = fiables or intervalles_periode
    par_jour: Dict[str, Dict[str, datetime]] = {}
    for iv in retenus:
        d = max(iv["debut"], debut)
        f = min(iv["fin"], fin)
        if f <= d:
            continue
        curseur = d
        while curseur < f:
            jour_debut, jour_fin = _bornes_jour(curseur)
            tranche_fin = min(f, jour_fin)
            cle = jour_debut.strftime("%Y-%m-%d")
            plage = par_jour.get(cle)
            if plage is None:
                par_jour[cle] = {"debut": curseur, "fin": tranche_fin}
            else:
                plage["debut"] = min(plage["debut"], curseur)
                plage["fin"] = max(plage["fin"], tranche_fin)
            curseur = jour_fin

    plages = [{"jour": cle, **v} for cle, v in sorted(par_jour.items())]
    total = sum((p["fin"] - p["debut"]).total_seconds() for p in plages)
    if total <= 0:
        return []

    axe: List[Dict[str, Any]] = []
    curseur_x = 0.0
    for i, p in enumerate(plages):
        secondes = (p["fin"] - p["debut"]).total_seconds()
        largeur = secondes / total * 100.0
        precedent = plages[i - 1]["jour"] if i else None
        replie = False
        if precedent:
            veille = datetime.strptime(p["jour"], "%Y-%m-%d") - timedelta(days=1)
            replie = veille.strftime("%Y-%m-%d") != precedent
        axe.append({
            "jour": p["jour"],
            "label": (_JOURS_COURTS[datetime.strptime(p["jour"], "%Y-%m-%d").weekday()]
                      + " " + datetime.strptime(p["jour"], "%Y-%m-%d").strftime("%d/%m")),
            "debut": p["debut"].strftime("%Y-%m-%dT%H:%M:%S"),
            "fin": p["fin"].strftime("%Y-%m-%dT%H:%M:%S"),
            "heures": round(secondes / 3600.0, 1),
            "x": round(curseur_x, 4),
            "largeur": round(largeur, 4),
            # Vrai quand des journees entieres sans saisie separent celle-ci de
            # la precedente : l'ecran y pose un trait, pas du vide.
            "coupure_avant": replie,
            "_d": p["debut"], "_f": p["fin"],
        })
        curseur_x += largeur
    return axe


def _position(axe: List[Dict[str, Any]], quand: datetime) -> float:
    """Position en % d'un instant sur l'axe replie. Sature aux bornes."""
    if not axe:
        return 0.0
    if quand <= axe[0]["_d"]:
        return 0.0
    for plage in axe:
        if quand <= plage["_f"]:
            if quand < plage["_d"]:
                return plage["x"]          # tombe dans un repli : debut de plage
            duree = (plage["_f"] - plage["_d"]).total_seconds()
            if duree <= 0:
                return plage["x"]
            avance = (quand - plage["_d"]).total_seconds() / duree
            return plage["x"] + avance * plage["largeur"]
    return 100.0


def _identite_slot(conn, no_dossier: str, saisies: List[Dict[str, Any]],
                   code_fin: str) -> Dict[str, Any]:
    """Reference, format et quantite d'un dossier, pour l'afficher sur son slot."""
    out = {"ref_produit_norm": None, "format": "", "laize_mm": None, "quantite": None}
    ref = _ref_produit(conn, no_dossier)
    out["ref_produit_norm"] = ref
    cols = _colonnes(conn, "produit_series")
    if ref and {"format", "laize_mm"} <= cols:
        row = conn.execute(
            """SELECT format, laize_mm FROM produit_series
                WHERE TRIM(no_dossier) = TRIM(?)
                   OR ref_produit_norm = ?
                ORDER BY CASE WHEN TRIM(no_dossier) = TRIM(?) THEN 0 ELSE 1 END,
                         date_fin DESC LIMIT 1""",
            (no_dossier, ref, no_dossier),
        ).fetchone()
        if row:
            out["format"] = _txt(row["format"])
            out["laize_mm"] = row["laize_mm"]
    qtes = [_f(x.get("quantite_traitee")) for x in saisies
            if _txt(x.get("operation_code")) == code_fin and _f(x.get("quantite_traitee")) > 0]
    if qtes:
        out["quantite"] = round(max(qtes), 0)
    return out


def frise(conn, debut: str, fin: str, machine: Any = "", code_fin: str = "89",
          code_debut: str = "01", code_annul: str = "90",
          presence: bool = False,
          code_arrivee: str = CODE_ARRIVEE_DEFAUT,
          code_depart: str = CODE_DEPART_DEFAUT) -> Dict[str, Any]:
    """Ce qui est passe sur les machines pendant la periode, pose sur un axe.

    Un dossier commence souvent avant la periode et finit apres : son slot est
    alors coupe, et porte un marqueur de debordement de chaque cote. Le tronquer
    sans le dire ferait croire a une production plus courte qu'elle ne fut.

    `presence` lit les pointages 86/87 et DECOUPE les slots sur les plages ou
    quelqu'un etait a la machine. Sans lui, un dossier ouvert le vendredi et
    repris le lundi se dessine en un seul rectangle qui traverse un samedi ou
    la machine n'a pas tourne — on lit une production qui n'a pas eu lieu.
    Les pointages ne sont pas dessines pour eux-memes : ils ne servent qu'a
    savoir ou la barre doit s'interrompre.
    """
    d_deb, d_fin = _dt(debut), _dt(fin)
    if d_deb is None or d_fin is None or d_fin <= d_deb:
        return {"vide": True, "axe": [], "lignes": []}

    cols = _colonnes(conn, "production_data")
    if not cols:
        return {"vide": True, "axe": [], "lignes": []}
    filtre_annule = " AND COALESCE(est_annule, 0) = 0" if "est_annule" in cols else ""
    params: List[Any] = [debut, fin]
    demandees = machines_demandees(machine)
    filtre_machine = _filtre_machines(demandees, params)

    couples = conn.execute(
        f"""SELECT DISTINCT TRIM(no_dossier) AS no_dossier, TRIM(machine) AS machine
              FROM production_data
             WHERE date_operation >= ? AND date_operation <= ?
               AND TRIM(COALESCE(no_dossier, '')) <> ''{filtre_annule}{filtre_machine}""",
        params,
    ).fetchall()

    presences = (presences_machines(conn, debut, fin, machine,
                                    code_arrivee=code_arrivee,
                                    code_depart=code_depart)
                 if presence else {})
    if not couples and not presences:
        return {"vide": True, "axe": [], "lignes": []}

    # Toutes les saisies du dossier, pas seulement celles de la periode : sinon
    # un dossier commence la veille perdrait son debut et sa premiere phase.
    brut: Dict[str, List[Dict[str, Any]]] = {}
    for c in couples:
        no_d = c["no_dossier"]
        if no_d not in brut:
            brut[no_d] = intervalles(_saisies(conn, no_d), debut, fin,
                                     tuple(c for c in (code_fin, code_annul) if _txt(c)))

    dans_periode: List[Dict[str, Any]] = []
    for ivs in brut.values():
        for iv in ivs:
            if iv["fin"] > d_deb and iv["debut"] < d_fin:
                if _est_demandee(iv["machine"], demandees):
                    dans_periode.append(iv)
    # Les presences entrent dans l'axe au meme titre que les saisies : un
    # conducteur arrive a 5 h qui ouvre son premier dossier a 6 h a bien fait
    # partie de la journee, et son heure ne doit pas se replier.
    pour_axe = dans_periode + [{"debut": p["debut"], "fin": p["fin"], "douteuse": False}
                               for plages in presences.values() for p in plages]
    axe = _axe_ouvre(pour_axe, d_deb, d_fin)
    if not axe:
        return {"vide": True, "axe": [], "lignes": []}

    par_machine: Dict[str, List[Dict[str, Any]]] = {}
    for no_d, ivs in brut.items():
        machines = {iv["machine"] for iv in ivs if iv["machine"]}
        for m in sorted(machines):
            if not _est_demandee(m, demandees):
                continue
            propres = [iv for iv in ivs if iv["machine"] == m]
            visibles = [iv for iv in propres if iv["fin"] > d_deb and iv["debut"] < d_fin]
            if not visibles:
                continue
            etendue = (min(iv["debut_brut"] for iv in propres),
                       max(iv["fin_brut"] for iv in propres))
            slot = _slot(propres, visibles, axe, d_deb, d_fin, no_d, etendue,
                         presences=(_plages_presence(presences[m])
                                    if presence and presences.get(m) else None))
            if slot:
                slot.update(_identite_slot(conn, no_d, _saisies(conn, no_d), code_fin))
                par_machine.setdefault(m, []).append(slot)

    lignes = []
    for m in sorted(par_machine):
        lignes.append({"machine": m,
                       "slots": sorted(par_machine[m], key=lambda s: s["x"])})

    for plage in axe:
        plage.pop("_d", None)
        plage.pop("_f", None)

    return {"vide": not lignes, "axe": axe, "lignes": lignes,
            "periode": {"debut": debut, "fin": fin}}


# En dessous de ce seuil, un passage ne coupe pas la barre. Un collegue qui
# saisit un code en passant — deux minutes entre deux heures de production —
# n'a pas « tenu la machine » : lui donner son cadre hacherait une journee
# normale en six rectangles illisibles, et le relais qu'on cherche a voir se
# perdrait dans le bruit. Son temps reste compte dans l'infobulle.
RELAIS_MIN_MIN = 10.0


def _cadres_par_conducteur(fenetres: List[Tuple[datetime, datetime]],
                           phases: List[Tuple[datetime, datetime, Dict[str, Any]]]
                           ) -> List[Tuple[datetime, datetime, str]]:
    """Chaque fenetre recoupee la ou la machine change de main.

    Un dossier tenu par deux conducteurs rendait un seul rectangle : le point
    de production l'attribuait a un nom, et on ne voyait ni ou finissait l'un
    ni ou commencait l'autre. Un cadre par conducteur le dit sans legende.

    La coupe tombe au debut de la premiere phase du nouveau conducteur, pas au
    milieu du trou qui precede : c'est l'heure a laquelle il a pris la machine.
    """
    out: List[Tuple[datetime, datetime, str]] = []
    for a, b in fenetres:
        dedans = [(s, e, iv) for (s, e, iv) in phases
                  if min(e, b) > max(s, a)]
        if not dedans:
            out.append((a, b, ""))
            continue
        # Les phases groupees par conducteur : [operateur, debut, fin, minutes]
        groupes: List[List[Any]] = []
        for s, e, iv in dedans:
            s, e = max(s, a), min(e, b)
            nom = _txt(iv.get("operateur"))
            minutes = (e - s).total_seconds() / 60.0
            if groupes and groupes[-1][0] == nom:
                groupes[-1][2] = max(groupes[-1][2], e)
                groupes[-1][3] += minutes
            else:
                groupes.append([nom, s, e, minutes])
        # Les passages trop courts sont absorbes par le groupe voisin, et deux
        # groupes du meme conducteur qui se retrouvent colles fusionnent.
        i = 0
        while len(groupes) > 1 and i < len(groupes):
            if groupes[i][3] >= RELAIS_MIN_MIN:
                i += 1
                continue
            cible = i - 1 if i > 0 else i + 1
            groupes[cible][1] = min(groupes[cible][1], groupes[i][1])
            groupes[cible][2] = max(groupes[cible][2], groupes[i][2])
            groupes[cible][3] += groupes[i][3]
            del groupes[i]
            i = max(0, i - 1)
            j = 1
            while j < len(groupes):
                if groupes[j][0] == groupes[j - 1][0]:
                    groupes[j - 1][2] = max(groupes[j - 1][2], groupes[j][2])
                    groupes[j - 1][3] += groupes[j][3]
                    del groupes[j]
                else:
                    j += 1
        # La fenetre est couverte de bout en bout : les bords vont aux extremes
        # et chaque coupe tombe la ou le conducteur suivant a pris la machine.
        for k, g in enumerate(groupes):
            deb = a if k == 0 else groupes[k][1]
            fin = b if k == len(groupes) - 1 else groupes[k + 1][1]
            if fin > deb:
                out.append((deb, fin, g[0]))
    return out


def _slot(tous: List[Dict[str, Any]], visibles: List[Dict[str, Any]],
          axe: List[Dict[str, Any]], d_deb: datetime, d_fin: datetime,
          no_dossier: str,
          etendue: Optional[Tuple[datetime, datetime]] = None,
          presences: Optional[List[Tuple[datetime, datetime]]] = None
          ) -> Optional[Dict[str, Any]]:
    """Un dossier sur une machine : sa barre, ses phases, ses debordements.

    `etendue` est l'etendue REELLE du dossier, hors fenetre. Les intervalles
    arrivent deja bornes a la periode ; s'y fier pour situer le dossier ferait
    croire qu'il a commence et fini dedans, et les marqueurs de debordement ne
    se leveraient jamais.

    `presences` decoupe la barre. Sans lui, un dossier ouvert le vendredi et
    repris le lundi occupe tout l'intervalle, samedi compris : le rectangle
    raconte une machine qui tourne alors que personne n'etait la. Avec lui, le
    dossier rend un fragment par plage de presence traversee, et les trous
    restent des trous. Les fragments portent la geometrie ; `x` et `largeur`
    gardent l'enveloppe, qui sert a ordonner les slots et a l'infobulle.
    """
    debut_reel = etendue[0] if etendue else min(iv["debut"] for iv in tous)
    fin_reelle = etendue[1] if etendue else max(iv["fin"] for iv in tous)
    d0 = max(debut_reel, d_deb)
    f0 = min(fin_reelle, d_fin)
    x = _position(axe, d0)
    fin_x = _position(axe, f0)
    largeur = max(fin_x - x, 0.35)          # un slot tres court reste cliquable

    # Les phases, dans l'ordre, sans chevauchement : deux conducteurs sur le
    # meme dossier se relaient, mais leurs saisies peuvent se croiser d'une
    # minute. On rabote plutot que de superposer deux rectangles. Elles sont
    # gardees en DATES : les fragments ont ensuite besoin de les redecouper,
    # et un pourcentage deja calcule ne se redecoupe pas.
    phases: List[Tuple[datetime, datetime, Dict[str, Any]]] = []
    borne = None
    for iv in sorted(visibles, key=lambda i: i["debut"]):
        s_deb = max(iv["debut"], d0)
        s_fin = min(iv["fin"], f0)
        if borne is not None and s_deb < borne:
            s_deb = borne
        if s_fin <= s_deb:
            continue
        borne = s_fin
        phases.append((s_deb, s_fin, iv))

    def _segments(cadre_deb: datetime, cadre_fin: datetime,
                  cadre_x: float, cadre_largeur: float) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        if cadre_largeur <= 0:
            return out
        for s_deb, s_fin, iv in phases:
            g_deb = max(s_deb, cadre_deb)
            g_fin = min(s_fin, cadre_fin)
            if g_fin <= g_deb:
                continue
            sx = _position(axe, g_deb)
            sf = _position(axe, g_fin)
            out.append({
                "categorie": iv["categorie"],
                "statut": statut_saisie(iv["categorie"]),
                "label": LIBELLES_CATEGORIES.get(iv["categorie"],
                                                 iv["categorie"].capitalize() or "Autre"),
                "operation": iv["operation"],
                "code": iv["code"],
                # Qui tenait la machine sur cette phase. Deux conducteurs se
                # relaient sur un meme dossier : sans ce nom, le ruban montre le
                # temps produit mais pas par qui, et le point de production
                # attribue la journee entiere au dernier passe.
                "operateur": iv["operateur"],
                "minutes": round((g_fin - g_deb).total_seconds() / 60.0, 1),
                "x": round(max(0.0, (sx - cadre_x) / cadre_largeur * 100.0), 3),
                "largeur": round(max(0.0, (sf - sx) / cadre_largeur * 100.0), 3),
            })
        return out

    derniere = max(tous, key=lambda i: i["debut"])
    # Les conducteurs dans l'ordre ou ils ont pris la machine, et seulement
    # ceux de la fenetre affichee : un point de production demande qui a
    # produit CE jour-la, pas qui a touche le dossier depuis son lancement.
    # L'ordre alphabetique, lui, faisait passer le releveur pour le demarreur.
    ordre: List[str] = []
    for iv in sorted(visibles or tous, key=lambda i: i["debut"]):
        nom = iv["operateur"]
        if nom and nom not in ordre:
            ordre.append(nom)
    slot: Dict[str, Any] = {
        "no_dossier": no_dossier,
        "client": _txt(derniere.get("client")),
        "designation": _txt(derniere.get("designation")),
        "operateurs": ordre,
        "debut": debut_reel.strftime("%Y-%m-%dT%H:%M:%S"),
        "fin": fin_reelle.strftime("%Y-%m-%dT%H:%M:%S"),
        "minutes": round(sum(iv["minutes"] for iv in tous), 1),
        "x": round(x, 3),
        "largeur": round(largeur, 3),
        "deborde_avant": debut_reel < d_deb,
        "deborde_apres": fin_reelle > d_fin,
        "segments": _segments(d0, f0, x, largeur),
    }
    # Aucune plage connue qui morde sur le dossier : on ne cache rien. Un
    # atelier qui ne pointe pas encore ses arrivees garde la barre entiere,
    # c'est un trace moins fin, pas un trace faux.
    if presences is None:
        fenetres = [(d0, f0)]
    else:
        fenetres = [(max(a, d0), min(b, f0)) for a, b in presences
                    if min(b, f0) > max(a, d0)]
        if not fenetres:
            return slot

    # Puis la coupe au relais : chaque fenetre rend un cadre par conducteur.
    cadres = _cadres_par_conducteur(fenetres, phases)
    if len(cadres) <= 1 and presences is None:
        # Un seul conducteur et aucune absence a montrer : la barre entiere
        # dit deja tout, la decouper n'ajouterait qu'un cadre autour d'elle.
        return slot

    fragments: List[Dict[str, Any]] = []
    for k, (a, b, nom) in enumerate(cadres):
        fx = _position(axe, a)
        ff = _position(axe, b)
        f_largeur = max(ff - fx, 0.35)
        fragments.append({
            "x": round(fx, 3),
            "largeur": round(f_largeur, 3),
            "debut": a.strftime("%Y-%m-%dT%H:%M:%S"),
            "fin": b.strftime("%Y-%m-%dT%H:%M:%S"),
            "operateur": nom,
            "deborde_avant": debut_reel < d_deb and k == 0,
            "deborde_apres": fin_reelle > d_fin and k == len(cadres) - 1,
            "segments": _segments(a, b, fx, f_largeur),
        })

    # Le libelle tient sur le fragment le plus large : ecrit sur chacun, il se
    # lirait comme autant de dossiers differents.
    porteur = max(range(len(fragments)), key=lambda k: fragments[k]["largeur"])
    for k, frag in enumerate(fragments):
        frag["libelle"] = (k == porteur)

    # Entre deux fragments, un liseré : le dossier n'est pas fini, il attend.
    slot["liens"] = [
        {"x": round(fragments[k]["x"] + fragments[k]["largeur"], 3),
         "largeur": round(max(fragments[k + 1]["x"]
                              - (fragments[k]["x"] + fragments[k]["largeur"]), 0.0), 3)}
        for k in range(len(fragments) - 1)
    ]
    slot["liens"] = [l for l in slot["liens"] if l["largeur"] > 0.05]
    slot["fragments"] = fragments
    slot["x"] = fragments[0]["x"]
    slot["largeur"] = round(fragments[-1]["x"] + fragments[-1]["largeur"]
                            - fragments[0]["x"], 3)
    return slot


def frise_dossier(conn, no_dossier: str) -> Dict[str, Any]:
    """La frise d'un seul dossier, sur sa propre etendue.

    Meme composant que la frise machine, borne au dossier : dans son
    compte-rendu, ce qui interesse n'est pas ce que la machine a fait autour,
    c'est l'enchainement de ses propres phases.
    """
    ivs = intervalles(_saisies(conn, no_dossier))
    if not ivs:
        return {"vide": True, "axe": [], "lignes": []}
    d_deb = min(iv["debut"] for iv in ivs)
    d_fin = max(iv["fin"] for iv in ivs)
    axe = _axe_ouvre(ivs, d_deb, d_fin)
    if not axe:
        return {"vide": True, "axe": [], "lignes": []}
    saisies = _saisies(conn, no_dossier)
    par_machine: Dict[str, List[Dict[str, Any]]] = {}
    for m in sorted({iv["machine"] for iv in ivs if iv["machine"]} or {""}):
        propres = [iv for iv in ivs if iv["machine"] == m] or ivs
        slot = _slot(propres, propres, axe, d_deb, d_fin, _txt(no_dossier))
        if slot:
            slot.update(_identite_slot(conn, no_dossier, saisies, "89"))
            par_machine.setdefault(m or "—", []).append(slot)
    for plage in axe:
        plage.pop("_d", None)
        plage.pop("_f", None)
    lignes = [{"machine": m, "slots": par_machine[m]} for m in sorted(par_machine)]
    return {"vide": not lignes, "axe": axe, "lignes": lignes,
            "periode": {"debut": d_deb.strftime("%Y-%m-%dT%H:%M:%S"),
                        "fin": d_fin.strftime("%Y-%m-%dT%H:%M:%S")}}
