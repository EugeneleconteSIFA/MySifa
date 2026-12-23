"""Phase de test : Access est la version de référence d'un OF (23/12/2026).

Tant qu'un OF n'est pas produit, MySifa suit la dernière version d'Access, quel
que soit son chemin (saisi ici, PDF importé, pont). Une case vide dans Access
n'efface rien. Un OF produit ne bouge plus : le pont lit la machine, la laize et
la matière sur la fiche d'aujourd'hui, pas sur celle du jour de la production.

Quand l'OF a été saisi dans MySifa ET dans Access, la saisie d'origine est gardée
(`of_comparaisons_access`) pour l'outil de comparaison des superadmins. L'ADV
n'en voit rien.

Se coupe par `OF_ACCESS_FAIT_FOI` (config.py) le jour où Access s'arrête : les
champs saisis dans MySifa redeviennent protégés, la comparaison reste lisible.
"""
from __future__ import annotations

import json
import unicodedata
from datetime import datetime
from typing import Any, Dict, List, Optional

import config
from app.services.documents_verite import appliquer_maj, est_vide, libelle_champ
from app.services.fiche_choix import cle_machine
from app.services.of_doublons import _jour, _nombre, produit, trouver_of

CHAMPS = (
    "delai_client", "machine", "laize", "matiere", "glassine", "adhesif_label", "ref_adhesif",
    "qte_adhesif_g", "qte_adhesif_kg", "qte_au_mille", "qte_etiquettes", "qte_bobines", "metrage",
    "nb_cartons", "nb_mandrins", "nb_tubes",
)
_TEXTES = {"matiere", "glassine", "adhesif_label", "ref_adhesif"}
_REF_DE = {"matiere": "matiere_ref_id", "glassine": "glassine_ref_id", "adhesif_label": "adhesif_ref_id"}
# MySifa arrondit ce qu'Access garde entier : 27654 pour 27654,1189.
_TOLERANCE = {"metrage": 1.0}


def actif() -> bool:
    return bool(config.OF_ACCESS_FAIT_FOI)


def _norme(v: Any) -> str:
    t = unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode()
    return " ".join(t.lower().split())


def _absent(champ: str, v: Any) -> bool:
    """Access met 0 quand la case n'est pas remplie."""
    if est_vide(v):
        return True
    return champ not in _TEXTES and champ not in ("delai_client", "machine") and _nombre(v) == 0


def pareil(champ: str, a: Any, b: Any) -> bool:
    if champ == "delai_client":
        return (_jour(a) or _norme(a)) == (_jour(b) or _norme(b))
    if champ == "machine":
        ca, cb = cle_machine(a), cle_machine(b)
        # « COHESIO » sans numéro ne contredit pas « Cohésio 1 ».
        return ca == cb or (bool(ca and cb) and not (ca[-1:].isdigit() and cb[-1:].isdigit())
                            and (ca.startswith(cb) or cb.startswith(ca)))
    if champ not in _TEXTES:
        try:
            return abs(float(a) - float(b)) <= _TOLERANCE.get(champ, 0.05)
        except (TypeError, ValueError):
            pass
    return _norme(a) == _norme(b)


def _lire(conn, of_id: int) -> Optional[Dict[str, Dict[str, Any]]]:
    try:
        r = conn.execute("SELECT mysifa, access, vu_le FROM of_comparaisons_access WHERE of_id = ?", (of_id,)).fetchone()
        return {"mysifa": json.loads(r["mysifa"]), "access": json.loads(r["access"]), "vu_le": r["vu_le"]} if r else None
    except Exception:  # base pas encore migrée
        return None


def _produit_fini(conn, of: Dict[str, Any]) -> bool:
    from app.routers.of_import import production_terminee
    return bool(of.get("termine")) or production_terminee(conn, of["id"])


def _photo(valeurs: Dict[str, Any]) -> Dict[str, Any]:
    out = {c: valeurs.get(c) for c in CHAMPS if not _absent(c, valeurs.get(c))}
    out["produit"] = produit(valeurs)
    return out


def _garder(conn, of_id: int, mysifa: Dict[str, Any], access: Dict[str, Any]) -> None:
    conn.execute("INSERT OR REPLACE INTO of_comparaisons_access (of_id, mysifa, access, vu_le) VALUES (?,?,?,?)",
                 (of_id, json.dumps(mysifa, ensure_ascii=False, default=str),
                  json.dumps(access, ensure_ascii=False, default=str),
                  datetime.now().strftime("%Y-%m-%dT%H:%M:%S")))


def noter(conn, of_id: int, mysifa: Dict[str, Any], access: Dict[str, Any]) -> None:
    """Pose la comparaison depuis deux lignes d'OF, sans rien écrire dans l'OF.
    Déjà posée : la saisie d'origine reste, la version Access se met à jour."""
    vu = _lire(conn, of_id)
    _garder(conn, of_id, vu["mysifa"] if vu else _photo(mysifa), _photo(access))


def _origine_mysifa(conn, of_id: int, ligne: Dict[str, Any]) -> Dict[str, Any]:
    """La saisie MySifa, sans ce que le pont y avait déjà comblé."""
    out = _photo(ligne)
    for h in conn.execute("SELECT champ, avant FROM documents_valeurs_historique WHERE table_nom = 'of_imports' "
                          "AND doc_id = ? AND origine = 'access_bridge' AND refuse = 0 ORDER BY id", (of_id,)):
        if est_vide(h["avant"]):
            out.pop(h["champ"], None)
    return out


def _detacher(champ: str, avant: Any, apres: Any) -> bool:
    """La matière d'Access est-elle une AUTRE matière, ou la même dite plus court ?"""
    a, b = set(_norme(avant).split()), set(_norme(apres).split())
    return bool(a) and not (a <= b or b <= a)


def appliquer_access(conn, of_id: int, valeurs: Dict[str, Any]) -> Optional[dict]:
    """Donne le dernier mot à Access sur un OF à produire. None si l'OF n'est pas
    concerné : l'appelant garde sa règle habituelle (cases vides seulement pour
    une valeur protégée)."""
    if not actif():
        return None
    ligne = conn.execute("SELECT * FROM of_imports WHERE id = ?", (of_id,)).fetchone()
    if ligne is None:
        return None
    ligne, vu = dict(ligne), _lire(conn, of_id)
    double = ligne.get("source") == "mysifa" or vu is not None
    if _produit_fini(conn, ligne) and not (double and vu is None):
        return None
    recu = _photo(valeurs)
    if not double:
        mysifa = {}
    elif vu is None:
        mysifa = _origine_mysifa(conn, of_id, ligne)
    else:
        mysifa, avant = vu["mysifa"], vu["access"]
        # Access a changé d'avis après coup sur une valeur que MySifa avait
        # juste : ce n'est pas une erreur de saisie de MySifa.
        for c, v in recu.items():
            if avant.get(c) is not None and mysifa.get(c) is not None \
                    and pareil(c, mysifa[c], avant[c]) and not pareil(c, avant[c], v):
                mysifa[c] = v
        recu = {**avant, **{c: v for c, v in recu.items() if v is not None}}
    if double:
        _garder(conn, of_id, mysifa, recu)
    # Même numéro, autre produit : l'un des deux numéros est faux, et réécrire
    # mélangerait deux OF. L'écart se montre, l'OF ne bouge pas.
    if recu.get("produit") and produit(ligne) and recu["produit"] != produit(ligne):
        return {"ecrits": [], "remplis": [], "corriges": [], "invalide": False, "motif": None,
                "conflits": [{"champ": "reference", "libelle": libelle_champ("reference"),
                              "actuel": produit(ligne), "propose": recu["produit"]}]}
    ecrire: Dict[str, Any] = {}
    for c in CHAMPS:
        v = valeurs.get(c)
        if _absent(c, v) or (not _absent(c, ligne.get(c)) and pareil(c, ligne[c], v)):
            continue
        ecrire[c] = v
    maj = appliquer_maj(conn, "of_imports", of_id, ecrire, origine="access_bridge", proteger_manuels=False)
    # Le lien vers MyStock désignait la matière d'avant.
    detaches = {_REF_DE[c]: None for c in ecrire
                if c in _REF_DE and ligne.get(_REF_DE[c]) and _detacher(c, ligne.get(c), ecrire[c])}
    if detaches:
        appliquer_maj(conn, "of_imports", of_id, detaches, origine="access_bridge",
                      proteger_manuels=False, autoriser_effacement=True)
    return maj


def _ecarts(vu: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    m, a = vu["mysifa"], vu["access"]
    out = []
    if m.get("produit") and a.get("produit") and m["produit"] != a["produit"]:
        out.append({"champ": "reference", "libelle": "produit", "mysifa": m["produit"], "access": a["produit"],
                    "genre": "produit"})
    for c in CHAMPS:
        if a.get(c) is None or (m.get(c) is not None and pareil(c, m[c], a[c])):
            continue
        out.append({"champ": c, "libelle": "délai client" if c == "delai_client" else libelle_champ(c),
                    "mysifa": m.get(c), "access": a[c], "genre": "corrige" if m.get(c) is not None else "rempli"})
    return out


def comparaison(conn, of_id: int) -> Optional[Dict[str, Any]]:
    vu = _lire(conn, of_id)
    if not vu:
        return None
    ecarts = _ecarts(vu)
    differents = {e["champ"] for e in ecarts}
    # Rempli dans MySifa, vide dans Access : ni un écart, ni une case identique.
    memes = [{"libelle": "délai client" if c == "delai_client" else libelle_champ(c), "champ": c,
              "mysifa": vu["mysifa"].get(c), "access": vu["access"].get(c)}
             for c in CHAMPS if c not in differents and (vu["mysifa"].get(c) is not None or vu["access"].get(c) is not None)]
    return {"vu_le": vu["vu_le"], "ecarts": ecarts, "autres": memes}


def nombres_ecarts(conn, ids: List[int]) -> Dict[int, int]:
    """{of_id: nombre d'écarts} des OF qui existent des deux côtés."""
    out = {}
    for i in ids:
        vu = _lire(conn, i)
        if vu:
            out[i] = len(_ecarts(vu))
    return out


def bilan(conn) -> Dict[str, Any]:
    """Où en est le test : OF identiques, OF avec écarts, et sur quelles cases."""
    ofs, cases = [], {}
    for r in conn.execute("SELECT o.id, o.of_numero, o.reference, o.format FROM of_comparaisons_access c "
                          "JOIN of_imports o ON o.id = c.of_id ORDER BY o.id DESC").fetchall():
        e = _ecarts(_lire(conn, r["id"]))
        for x in e:
            n = cases.setdefault(x["libelle"], {"libelle": x["libelle"], "corriges": 0, "remplis": 0})
            n["remplis" if x["genre"] == "rempli" else "corriges"] += 1
        ofs.append({"id": r["id"], "of_numero": r["of_numero"], "produit": produit(dict(r)), "ecarts": len(e)})
    attente = conn.execute("SELECT COUNT(*) FROM of_imports WHERE source = 'mysifa' "
                           "AND id NOT IN (SELECT of_id FROM of_comparaisons_access)").fetchone()[0]
    return {"compares": len(ofs), "identiques": sum(1 for o in ofs if not o["ecarts"]), "en_attente": attente,
            "cases": sorted(cases.values(), key=lambda x: -(x["corriges"] + x["remplis"])),
            "ofs": [o for o in ofs if o["ecarts"]]}


# ── OF créé dans Access d'abord ──────────────────────────────────────────

def _quantite_proche(saisie: Any, access: Any) -> bool:
    s, a = _nombre(saisie), _nombre(access)
    return s == 0 or s == a or (a > 0 and abs(s - a) <= config.OF_ACCESS_ECART_QTE * a)


def of_access_a_completer(conn, numero: Any, reference: Any, quantite: Any) -> Optional[Dict[str, Any]]:
    """L'OF d'Access (pont ou PDF) que la création en cours dans MySifa désigne :
    même numéro, même produit, quantité vide ou proche (`OF_ACCESS_ECART_QTE`), à
    produire, et seul dans ce cas."""
    p = produit({"reference": reference})
    if not actif() or not p:
        return None
    trouves = []
    for o in trouver_of(conn, numero, reference):
        l = dict(conn.execute("SELECT * FROM of_imports WHERE id = ?", (o["id"],)).fetchone())
        if l.get("source") != "mysifa" and produit(l) == p and _quantite_proche(quantite, l["qte_etiquettes"]) \
                and _lire(conn, l["id"]) is None and not _produit_fini(conn, l):
            trouves.append(l)
    return trouves[0] if len(trouves) == 1 else None


def second_of(conn, numero: Any, reference: Any, quantite: Any) -> bool:
    """Le numéro est pris par un OF d'Access d'une autre quantité, et par aucun
    OF de cette quantité-là : la création en fait un second."""
    q = _nombre(quantite)
    if not actif() or q <= 0:
        return False
    pris = [dict(conn.execute("SELECT source, qte_etiquettes FROM of_imports WHERE id = ?", (o["id"],)).fetchone())
            for o in trouver_of(conn, numero, reference)]
    return any(o["source"] != "mysifa" for o in pris) and all(_nombre(o["qte_etiquettes"]) != q for o in pris)


def completer_of_access(conn, of: Dict[str, Any], champs: Dict[str, Any], qui: Optional[str], le: str) -> None:
    """Range la saisie MySifa dans l'OF d'Access : ses valeurs restent, MySifa
    apporte ce qu'Access n'envoie pas (outillage, conditionnement, palette…)."""
    _garder(conn, of["id"], _photo(champs), _photo(of))
    ecrire = {}
    for c, v in champs.items():
        if c == "of_numero" or est_vide(v):
            continue
        # Access range le nom de la fiche dans `reference` et `format`.
        if c in ("reference", "format") or (_absent(c, of.get(c)) if c in CHAMPS else est_vide(of.get(c))):
            ecrire[c] = v
    for c, ref in _REF_DE.items():
        if ref in ecrire and c not in ecrire and _detacher(c, of.get(c), champs.get(c)):
            del ecrire[ref]
    appliquer_maj(conn, "of_imports", of["id"], ecrire, origine="manuel", auteur=qui,
                  proteger_manuels=False, marquer_manuels=True)
    conn.execute("UPDATE of_imports SET cree_par = ?, cree_le = ? WHERE id = ?", (qui, le, of["id"]))
