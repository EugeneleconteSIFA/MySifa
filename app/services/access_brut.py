"""
Copie intégrale des bases Access, et ce que MySifa en tire.

Les scripts du poste Windows envoient chaque ligne ENTIÈRE, sans choisir : la
correspondance avec les colonnes de MySifa vit ici. Une donnée à afficher plus
tard est donc déjà en base, sans toucher de nouveau au poste Windows.

`access_brut.source` :
  « fiches »            la table fiches_techniques, clé = référence
  « of »                la table t_of, clé = numéro d'OF
  « table:<nom> »       toute autre table, clé = rang de la ligne
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional

# Jamais gardé, même si une table Access en porte.
_SECRET = re.compile(r"passw|passe\b|mot_?de_?passe|\bmdp\b|\bpwd\b|secret|token|api_?key|iban|salaire", re.I)

# Colonne Access → colonne de la fiche. Seulement celles que le script ne
# convertit pas lui-même. Toutes en texte : Access écrit « Maxi 200 mm ».
FICHE = {
    "date_creation": "date_creation",
    "eticoins": "eti_coins",
    "nbavance": "mod_nb_avance",
    "outilnumerofournisseur": "outil1_numero_fournisseur",
    "matsupport_rempl": "support_remplacement",
    "matglassine_rempl": "glassine_remplacement",
    "matlong": "matiere_longueur",
    "matprotect": "matiere_protect",
    "matiere_divers": "matiere_divers",
    "matquantite_type": "qte_type",
    "matquantite_unite": "qte_unite",
    "pant4": "tete4_pantone",
    "anilox4": "tete4_anilox",
    "composition4": "tete4_composition",
    "impression_divers": "impression_divers",
    "enroulement_commentaires": "enroulement_commentaires",
    "choix_tolerance": "tolerance",
    "choix_bobinettes_completes": "bobinettes_completes",
    "nb_etiquette_numerique": "nb_etiq_numerique",
    "problemes": "problemes",
    "plieuse_nb_dents": "plieuse_nb_dents",
    "plieuse_nb_pouces": "plieuse_nb_pouces",
    "plieuse_timing_cam": "plieuse_timing_cam",
    "plieuse_pos_cam": "plieuse_pos_cam",
}
OF = {"observations": "observations"}

# Données gardées mais sans case sur la feuille : montrées telles quelles dans
# la fenêtre, avec le libellé de l'écran.
AUTRES_FICHE = {
    "outilnumerofournisseur": "Outil 1, n° fournisseur",
    "pant5": "Pantone 5", "anilox5": "Anilox 5", "composition5": "Composition 5",
    "pant6": "Pantone 6", "anilox6": "Anilox 6", "composition6": "Composition 6",
    "etiquette_client_matiere": "Étiquette client, matière",
    "etiquette_client_adhesif": "Étiquette client, adhésif",
    "etiquette_client_reference": "Étiquette client, référence",
    "etiquette_client_conditionnement": "Étiquette client, conditionnement",
    "quantite_par_carton": "Quantité par carton",
    "reglage_enrouleur": "Réglage enrouleur", "reglage_derouleur": "Réglage dérouleur",
    "plieuse_timing_cam": "Plieuse, timing cam", "plieuse_pos_cam": "Plieuse, position cam",
    "plieuse_nb_pouces": "Plieuse, nb pouces", "plieuse_nb_dents": "Plieuse, nb dents",
    "cohesio_passage_sortie": "Cohésio, passage sortie",
    "cohesio_passage_papier": "Cohésio, passage papier",
    "cohesio_programme": "Cohésio, programme",
    "reglage_presseur_arriere": "Presseur arrière",
    "reglage_pression_outil": "Pression outil", "reglage_barre": "Réglage barre",
    "lien_fichier1": "Fichier lié 1", "lien_fichier2": "Fichier lié 2",
    "lien_fichier3": "Fichier lié 3",
}


def _norm(texte: Any) -> str:
    t = unicodedata.normalize("NFKD", str(texte or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", t.lower()).strip("_")


def cle_ligne(texte: Any) -> str:
    return " ".join(str(texte or "").split()).lower()


def nettoyer(donnees: Optional[dict]) -> Dict[str, Any]:
    """Cases remplies seulement, sans rien qui ressemble à un secret."""
    out = {}
    for k, v in (donnees or {}).items():
        if v is None or (isinstance(v, str) and not v.strip()) or _SECRET.search(str(k)):
            continue
        out[str(k)] = v.strip() if isinstance(v, str) else v
    return out


def garder(conn, source: str, cle: Any, donnees: Optional[dict], passage: Optional[str] = None) -> None:
    conn.execute(
        """INSERT INTO access_brut (source, cle, donnees, passage, recu_le) VALUES (?,?,?,?,?)
           ON CONFLICT(source, cle) DO UPDATE SET
             donnees = excluded.donnees, passage = excluded.passage, recu_le = excluded.recu_le""",
        (source, cle_ligne(cle), json.dumps(nettoyer(donnees), ensure_ascii=False, sort_keys=True),
         passage, datetime.now().strftime("%Y-%m-%dT%H:%M:%S")),
    )


def lire(conn, source: str, cle: Any) -> Dict[str, Any]:
    try:
        r = conn.execute("SELECT donnees FROM access_brut WHERE source = ? AND cle = ?",
                         (source, cle_ligne(cle))).fetchone()
        return json.loads(r["donnees"]) if r else {}
    except Exception:  # table absente : base pas encore migrée
        return {}


def _texte(v: Any) -> str:
    if isinstance(v, bool):
        return "Oui" if v else "Non"
    if isinstance(v, float):
        return ("%.4f" % v).rstrip("0").rstrip(".").replace(".", ",")
    m = re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)T00:00:00", str(v))
    return "%s/%s/%s" % (m[3], m[2], m[1]) if m else str(v).strip()


def traduire(donnees: Optional[dict], correspondances: Dict[str, str]) -> Dict[str, str]:
    """{colonne MySifa: texte} des cases remplies."""
    par_nom = {str(k).lower(): v for k, v in nettoyer(donnees).items()}
    out = {col: _texte(par_nom[a]) for a, col in correspondances.items() if a in par_nom}
    if out.get("date_creation") == "0":  # case jamais remplie dans Access
        del out["date_creation"]
    return out


def autres_donnees_fiche(conn, reference: Any) -> List[Dict[str, str]]:
    par_nom = {k.lower(): v for k, v in lire(conn, "fiches", reference).items()}
    return [{"libelle": lib, "valeur": _texte(par_nom[a])}
            for a, lib in AUTRES_FICHE.items() if a in par_nom]


# ── Outils ───────────────────────────────────────────────────────────────
#
# L'OF Access imprime angle, CP, vitesse, pression et fournisseur depuis sa
# tables outil_COHESIO et outil_DSI (essai sur le poste du 22/12/2026 : « Code
# outil », « Angles coupe », « N° Magnétique », « N de tour », « vitesse-1 »,
# « Pression-1 », « ID Fourn »). On ne lit que des noms de colonnes sans
# équivoque, et rien si deux lignes se contredisent : une case vide vaut mieux
# qu'un réglage faux sur un OF.
_COL_NUMERO = re.compile(r"^(id_?)?(n|no|num|numero|ref|reference)?_?(d_)?(outil|plaque)s?"
                         r"(_?(sifa|numero_?sifa|num|no|numero))?$|^(n|no|num|numero|reference)(_?sifa)?$"
                         r"|^code_(d_)?outil$")
_COL_OUTIL = {
    "forme": re.compile(r"^(forme|type_forme|forme_(d_)?outil|outil_forme)$"),
    "angle": re.compile(r"^(angle|angles?_(de_)?coupe|outil_angle|angle_outil)$"),
    "mag": re.compile(r"^(mag|((n|no|num|numero)_)?magnetique|cylindre_magnetique|outil_?magnetique|outil_mag)$"),
    "cp": re.compile(r"^(cp|contre_partie|contrepartie|outil_cp|cp_outil)$"),
    "hauteur": re.compile(r"^(hauteur|hauteur_(de_)?coupe|outil_hauteur|hauteur_outil)$"),
    "nb_tours": re.compile(r"^(nb_?(de_)?tours?|nombre_(de_)?tours?|n_de_tours?|tours)$"),
    "vitesse": re.compile(r"^(vitesse|vitesse_(1|max|maxi|outil)|outil_vitesse)$"),
    "press_dec": re.compile(r"^(press(ion)?_?(de_)?dec(oupe)?|press(ion)?_(1|outil))$"),
    "fournisseur": re.compile(r"^(fournisseur|nom_fournisseur|outil_fournisseur|fournisseur_outil|fabricant|id_fourn)$"),
}

# Access met 0 quand le réglage n'est pas renseigné (833 pressions, 503 vitesses).
_ZERO_EST_VIDE = {"vitesse", "press_dec"}


def _attributs(donnees: Dict[str, Any]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for k, v in donnees.items():
        n = _norm(k)
        for attribut, motif in _COL_OUTIL.items():
            if motif.match(n):
                # Trois décimales, comme sur l'OF Access : « 31612,019 ».
                if attribut == "nb_tours" and isinstance(v, float):
                    v = round(v, 3)
                out.setdefault(attribut, _texte(v))
    return out


def outil_access(conn, numero: Any) -> Dict[str, str]:
    """{angle, cp, vitesse…} de l'outil, lus dans la table d'outils d'Access.

    Une table compte comme table d'outils si une même ligne porte le numéro
    ET au moins deux caractéristiques. Deux lignes qui divergent sur une
    caractéristique la laissent vide, un 0 comptant comme une valeur.
    """
    cible = cle_ligne(numero)
    if not cible:
        return {}
    # La valeur entière, telle que json.dumps l'écrit, et sans LIMIT : chercher
    # « 20 » n'importe où ramenait des milliers de lignes, coupées avant la bonne.
    motifs = ['%"' + str(numero).strip().replace("%", "") + '"%']
    if cible.isdigit():
        motifs += ["%: " + cible + suite + "%" for suite in (",", "}", ".0,", ".0}")]
    try:
        rows = conn.execute(
            "SELECT donnees FROM access_brut WHERE source LIKE 'table:%' AND ("
            + " OR ".join(["donnees LIKE ?"] * len(motifs)) + ")", motifs,
        ).fetchall()
    except Exception:
        return {}
    vus: Dict[str, set] = {}
    for r in rows:
        d = json.loads(r["donnees"])
        if not any(_COL_NUMERO.match(_norm(k)) and cle_ligne(_texte(v)) == cible for k, v in d.items()):
            continue
        attributs = _attributs(d)
        if len(attributs) < 2:
            continue
        for a, v in attributs.items():
            vus.setdefault(a, set()).add(v)
    return {a: next(iter(v)) for a, v in vus.items()
            if len(v) == 1 and not (a in _ZERO_EST_VIDE and v == {"0"})}


def cases_outil(conn, rang: int, numero: Any) -> Dict[str, Any]:
    """Les mêmes, sous les noms de colonnes de l'OF (outil_1_angle…)."""
    out: Dict[str, Any] = {}
    for a, v in outil_access(conn, numero).items():
        if a == "hauteur":  # colonne REAL
            try:
                v = float(v.replace(",", "."))
            except ValueError:
                continue
        out["outil_%d_%s" % (rang, a)] = v
    return out


def table_debut_fin(conn, source: str, lignes: Iterable[dict], rang: int, passage: str, fin: bool) -> int:
    """Un lot de lignes d'une table. Au dernier lot, les lignes disparues
    d'Access disparaissent ici ; un passage interrompu n'efface rien."""
    n = 0
    for i, ligne in enumerate(lignes):
        garder(conn, source, "%07d" % (rang + i), ligne, passage)
        n += 1
    if fin and (rang + n) > 0:
        conn.execute("DELETE FROM access_brut WHERE source = ? AND COALESCE(passage,'') <> ?",
                     (source, passage))
    return n
