"""Saisie prod › widget « Poids de colle » : ce que le dossier en cours dit.

Le calcul (classeur « application excel calcul de poids adhésif » de
l'atelier) se fait dans le navigateur :

    surface (mm²) = laize × hauteur − 4 × (r² − π r² / 4)   étiquette rectangle
                  = π × (Ø / 2)²                            étiquette ronde
    adhésif (g/m²) = (poids pesé − surface × n × (frontal [+ glassine]
                      + encre × couverture)) / (surface × n)

Ce module ne fournit que les entrées : le format du dossier (le dossier
d'abord, la fiche technique en repli), le rayon des coins, le papier, la
glassine et les anilox de la fiche, rapprochés du référentiel des épaisseurs
matière (`mp_metrage_epaisseurs`, colonne `grammage_gsm`).

Le rapprochement se fait sur le texte : `support_ref_id` existe, mais les
matières MyStock n'ont pas de grammage (`weight_gsm` vide partout au
2 novembre 2026). Une correspondance ambiguë (« THERMIQUE ECO » : Kanzan ou
Jujo ?) n'est pas tranchée : les candidats sont rendus, l'opérateur choisit.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Optional

_RE_ROND = re.compile(r"\brond", re.I)


def _mots(texte) -> list:
    s = unicodedata.normalize("NFKD", str(texte or "")).encode("ascii", "ignore").decode().lower()
    return [m for m in re.split(r"[^a-z0-9]+", s) if m]


def _meme_mot(a: str, b: str) -> bool:
    """« therm » = « thermique », « pro » = « protege » : préfixe de 3 lettres
    au moins. Les nombres doivent être égaux (« 80 » n'est pas « 800 »)."""
    if a == b:
        return True
    if a.isdigit() or b.isdigit():
        return False
    court, long_ = sorted((a, b), key=len)
    return len(court) >= 3 and long_.startswith(court)


def _contenu(petit: list, grand: list) -> bool:
    return bool(petit) and all(any(_meme_mot(p, g) for g in grand) for p in petit)


def correspondance(texte, lignes: list, famille: str) -> dict:
    """{"choix": ligne | None, "candidats": [lignes]} pour un texte de fiche.

    Une ligne du référentiel dont tous les mots sont dans le texte de la fiche
    gagne (« Vélin » pour « VELIN ETIWELL »), la plus précise d'abord. À
    défaut, celles qui contiennent tous les mots de la fiche sont candidates
    (« THERMIQUE ECO » → Thermique Eco Kanzan, Thermique Eco Jujo) ; une seule
    suffit à choisir. Enfin, les plus proches sont proposées sans être choisies.
    """
    mf = _mots(texte)
    if not mf:
        return {"choix": None, "candidats": []}
    pool = [l for l in lignes if l.get("famille") == famille and l.get("grammage_gsm") is not None]
    pleins = [(len(_mots(l["libelle"])), l) for l in pool if _contenu(_mots(l["libelle"]), mf)]
    if pleins:
        top = max(n for n, _ in pleins)
        meilleurs = [l for n, l in pleins if n == top]
        if len({l["grammage_gsm"] for l in meilleurs}) == 1:
            return {"choix": meilleurs[0], "candidats": meilleurs}
        return {"choix": None, "candidats": meilleurs}
    partiels = [l for l in pool if _contenu(mf, _mots(l["libelle"]))]
    if partiels:
        return {"choix": partiels[0] if len(partiels) == 1 else None, "candidats": partiels}
    # Dernier recours, sans choisir : les lignes qui partagent le plus de mots
    # avec la fiche, deux au moins (« THERMIQUE ECO BPA » → les Thermique Eco).
    communs = [(sum(1 for m in mf if any(_meme_mot(m, x) for x in _mots(l["libelle"]))), l) for l in pool]
    top = max((n for n, _ in communs), default=0)
    return {"choix": None, "candidats": [l for n, l in communs if n == top] if top >= 2 else []}


def correspondance_anilox(texte, lignes: list):
    """« 400 L », « 400 lignes », « 400L » → la ligne anilox « 400L »."""
    m = re.search(r"\d+", str(texte or ""))
    if not m:
        return None
    for l in lignes:
        if l.get("famille") != "anilox" or l.get("grammage_gsm") is None:
            continue
        n = re.search(r"\d+", l["libelle"] or "")
        if n and n.group(0) == m.group(0):
            return l
    return None


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f > 0 else None


def imprime(ft: dict):
    """Le produit est-il imprimé ? True, False, ou None si la fiche ne le dit pas.

    Une couleur au compteur ou une tête renseignée (pantone, couleur) suffit.
    Sans impression = compteur à zéro ET aucune tête : c'est ce qui écarte la
    tenue d'encre de l'inspection des produits finis. Un compteur vide sans
    tête ne conclut rien (80 fiches sur 998 au 10/12/2026).
    """
    if not ft:
        return None
    tetes = any((ft.get(f"tete{t}_{c}") or "").strip()
                for t in (1, 2, 3) for c in ("pantone", "couleur"))
    nb = ft.get("nb_couleurs")
    try:
        nb = int(nb) if nb is not None and str(nb).strip() != "" else None
    except (TypeError, ValueError):
        nb = None
    if tetes or (nb or 0) > 0:
        return True
    if nb == 0:
        return False
    return None


def contexte(conn, no_dossier: str, lignes: list) -> dict:
    """Entrées du calcul pour un dossier. Tout champ inconnu vaut None."""
    vide = {"no_dossier": no_dossier or None, "fiche": None, "format": None,
            "papier": None, "glassine": None, "anilox": []}
    ref = (no_dossier or "").strip()
    if not ref:
        return vide
    vide["enduite"] = matiere_enduite(conn, ref)
    pe = conn.execute(
        """SELECT id, format_l, format_h, laize FROM planning_entries
            WHERE TRIM(reference) = ? OR TRIM(COALESCE(numero_of, '')) = ?
            ORDER BY (statut = 'en_cours') DESC, id DESC LIMIT 1""",
        (ref, ref),
    ).fetchone()
    if not pe:
        return vide

    from app.routers.besoins_matieres import _SQL_PE_UN, _load_dossiers

    rows = _load_dossiers(conn, _SQL_PE_UN, (pe["id"],))
    ft_id = rows[0].get("ft_id") if rows else None
    ft = None
    if ft_id:
        ft = conn.execute(
            """SELECT id, reference, format, eti_laize, eti_longueur, eti_rayons,
                      support, glassine, tete1_anilox, tete2_anilox, tete3_anilox,
                      outil1_nb_front, mod_nb_front, mod_laize, laize_optimale, laize,
                      nb_couleurs, tete1_pantone, tete1_couleur, tete2_pantone,
                      tete2_couleur, tete3_pantone, tete3_couleur
                 FROM fiches_techniques WHERE id = ?""",
            (ft_id,),
        ).fetchone()
    ft = dict(ft) if ft else {}

    laize = _num(pe["format_l"]) or _num(ft.get("eti_laize"))
    hauteur = _num(pe["format_h"]) or _num(ft.get("eti_longueur"))
    ronde = bool(_RE_ROND.search(ft.get("format") or ""))
    fmt = None
    if laize or hauteur:
        fmt = {"forme": "ronde" if ronde else "rectangle", "laize": laize, "hauteur": hauteur,
               "rayon": float(ft["eti_rayons"]) if ft.get("eti_rayons") is not None else None,
               "diametre": laize if ronde else None, "texte": (ft.get("format") or "").strip() or None,
               "source": "dossier" if _num(pe["format_l"]) else "fiche"}

    def matiere(champ, famille):
        txt = (ft.get(champ) or "").strip()
        if not txt:
            return None
        c = correspondance(txt, lignes, famille)
        return {"texte": txt, "choix": c["choix"]["id"] if c["choix"] else None,
                "candidats": [l["id"] for l in c["candidats"]]}

    anilox = []
    for t in (1, 2, 3):
        txt = (ft.get(f"tete{t}_anilox") or "").strip()
        if txt:
            l = correspondance_anilox(txt, lignes)
            anilox.append({"tete": t, "texte": txt, "choix": l["id"] if l else None})

    fronts_info = fronts_dossier(ft, (rows[0].get("of_laize") if rows else None) or _num(pe["laize"])) if ft else {}
    fronts = fronts_info.get("valeur")

    return {
        "no_dossier": ref,
        "fiche": {"id": ft["id"], "reference": ft.get("reference"),
                  "nb_fronts": int(fronts) if fronts else None,
                  "fronts": fronts_info,
                  "imprime": imprime(ft)} if ft else None,
        "enduite": matiere_enduite(conn, ref),
        "format": fmt,
        "papier": matiere("support", "frontal"),
        "glassine": matiere("glassine", "glassine"),
        "anilox": anilox,
    }


def fronts_dossier(ft: dict, laize_dossier: Optional[float]) -> dict:
    """Nombre de fronts à peser dans l'inspection des produits finis, compté
    de deux façons.

    1. La fiche : `coherence_fiche.nb_fronts()` (outil, puis module > 1).
    2. La bobine du dossier : laize de l'OF ou du planning ÷ laize du module.

    Retour du 18/12/2026 : la fiche 1153/0027 dit 7 fronts (outil calculé
    sur 510 mm), le dossier tourne en 570 mm, soit 8 fronts ; le conducteur
    en ajoutait un à chaque contrôle. Sur les validations depuis le 20/11, à
    chaque désaccord (2 contre 4, 3 contre 5, 7 contre 8) le conducteur a pesé
    le nombre donné par la bobine du dossier. Elle prime donc ; la fiche ne
    sert que quand le dossier ne dit pas sa laize.

    Retourne { valeur, source, fiche, bobine, laize, mod_laize } — `source`
    ∈ 'bobine' | 'fiche' | None.
    """
    from app.services.coherence_fiche import nb_fronts as _nb_fronts, nb_fronts_geometrique
    fiche = _nb_fronts(ft or {})["valeur"]
    fiche = int(fiche) if fiche else None
    laize = _num(laize_dossier)
    mod_laize = _num((ft or {}).get("mod_laize"))
    bobine = nb_fronts_geometrique(ft or {}, laize) if laize and mod_laize else None
    bobine = bobine if bobine and bobine >= 1 else None
    if bobine:
        valeur, source = bobine, "bobine"
    elif fiche:
        valeur, source = fiche, "fiche"
    else:
        valeur, source = None, None
    return {"valeur": valeur, "source": source, "fiche": fiche, "bobine": bobine,
            "laize": laize, "mod_laize": mod_laize}


def matiere_enduite(conn, no_dossier: str):
    """Le dossier tourne-t-il sur une matière déjà enduite ? True, False, None.

    Retour du 21/12/2026 : sur une matière enduite (complexe), la Cohésio ne
    pose pas de colle ; le calculateur de grammage de colle n'a pas de sens
    dans l'inspection des produits finis et s'efface. La pesée reste.

    1. Les bobines scannées en Traça sur ce dossier
       (`fab_matieres_utilisees.categorie_bobine`) : c'est la matière réellement
       montée. Un frontal scanné → False, même à côté d'une matière enduite
       (une partie du dossier est enduite sur la machine) ; seulement des
       matières enduites → True.
    Rien de scanné → None, le calculateur reste. La fiche ne tranche pas : son
    `support` nomme le frontal (« VELIN ETIWELL »), et le référentiel n'a
    qu'une ligne générique « Matière enduite » (21/12/2026).
    """
    cats = set()
    try:
        for r in conn.execute(
            """SELECT DISTINCT categorie_bobine FROM fab_matieres_utilisees
               WHERE TRIM(COALESCE(no_dossier, '')) = ? AND categorie_bobine IS NOT NULL""",
            ((no_dossier or "").strip(),),
        ).fetchall():
            cats.add(str(r[0]))
    except Exception:
        cats = set()
    if "frontal" in cats:
        return False
    if "complexe" in cats:
        return True
    return None
