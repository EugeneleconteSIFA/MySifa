"""Le marché RVGI que désigne un numéro d'OF : « Marché 798- L3 » (23/12/2026).

Un marché vit dans `cdm_entete` / `cdm_ligne`, pas dans les commandes clients :
la recherche de commandes ne le voit pas, et l'OF partait sans quantité.

La ligne se choisit par le PRODUIT ; le numéro de ligne ne sert qu'à départager.
« Marché 792/2 » portait 83/0005 alors que la ligne 2 du 792 est 1343/0006 : une
ligne d'un autre produit n'est jamais proposée. Un marché se produit souvent en
plusieurs fois (795 L1 : 500 000 au marché, 252 000 à l'OF) : la quantité se
propose, elle ne se pose pas toute seule.
"""
import re
from typing import Any, Dict, Optional

from app.services.of_doublons import produit

_MARCHE = re.compile(r"\bmarch[ée]s?\s*(?:n°\s*)?(\d{2,4})(?!\d)", re.IGNORECASE)
_LIGNE = re.compile(r"(?:\bL|\bligne\s*)(\d{1,2})\b", re.IGNORECASE)


def marche_de_of(numero: Any, reference: Any, fiche: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """{id, numero, ligne, article, designation, qte, messages} ou None."""
    texte = str(numero or "")
    p = produit({"reference": reference})
    nums = list(dict.fromkeys(int(n) for n in _MARCHE.findall(texte)))
    if not p or not nums:
        return None
    from app.services import erp_mirror as miroir
    from app.services.of_proposition import _entier_texte, _ROULEAUX_TETE, _nombre, quantite_etiquettes, unite_de_vente
    try:
        with miroir.get_erp_db() as c:
            tables = miroir.tables_presentes(c)
            if "cdm_ligne" not in tables or "cdm_entete" not in tables:
                return None
            # L'entête encore active, comme pour les commandes : supprimée,
            # elle laisse ses lignes orphelines dans le miroir.
            rows = [dict(r) for r in c.execute(
                "SELECT l.id, l.numero, l.ligne, l.code1, l.code2, l.qte, l.cuv, l.des1, l.des2, l.des3, e.rs AS client "
                "  FROM cdm_ligne l JOIN cdm_entete e ON e.numero = l.numero AND e.corbeille = 0 "
                " WHERE l.corbeille = 0 AND l.numero IN (%s) ORDER BY l.numero, l.ligne" % ",".join("?" * len(nums)), nums)]
            unites = {}
            if "fic_ua" in tables:
                for u in c.execute("SELECT code, lib1, nombre FROM fic_ua WHERE corbeille = 0"):
                    unites[str(u["code"] or "").strip()] = (str(u["lib1"] or "").strip(), _nombre(u["nombre"]) or 0.0)
    except Exception:
        return None
    lignes = [r for r in rows if produit({"reference": "%s/%s" % (str(r["code1"] or "").strip(), str(r["code2"] or "").strip())}) == p]
    if len(lignes) > 1:
        cite = _LIGNE.search(texte)
        lignes = [r for r in lignes if cite and str(r["ligne"]) == cite.group(1)]
    if len(lignes) != 1:
        return None
    r = lignes[0]
    unite, par_unite = unite_de_vente(r["cuv"], unites, r["des1"], r["des2"], r["des3"])
    rouleaux = _ROULEAUX_TETE.search(str(r["des1"] or ""))
    qte, messages = quantite_etiquettes({"lignes": [{
        "numero": r["numero"], "ligne": r["ligne"], "qte": _nombre(r["qte"]), "unite": unite, "par_unite": par_unite,
        "rouleaux_par_unite": _entier_texte(rouleaux.group(1)) if rouleaux else None}]}, fiche)
    return {"id": r["id"], "numero": r["numero"], "ligne": r["ligne"], "article": p, "client": r["client"],
            "designation": (r["des1"] or "").strip() or None, "qte": qte, "messages": messages}
