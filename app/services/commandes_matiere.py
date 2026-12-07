"""Les commandes matière en cours : ce que RVGI attend encore des fournisseurs.

Une commande fournisseur RVGI est une suite de lignes `cdf_ligne`, une par
article et par laize (`code3`). `lpos` dit où en est la ligne :

    0  rien reçu        1  reçue en partie        2  soldée

Une ligne est donc « en commande » tant que `lpos` vaut 0 ou 1. Ce qui reste à
recevoir est la quantité commandée moins les réceptions `lif_ligne` déjà
saisies sur cette ligne. Relevé du 07/12/2026 : 191 lignes ouvertes, dont
seulement 4 en réception partielle.

L'article se rattache à une matière MyStock par `erp_article_matiere` — la
même table que la réception RVGI — et la quantité passe dans l'unité du
magasin par `reception_rvgi.convertir` : pour une bobine, RVGI compte en
mètres linéaires malgré un `cua` en mètres carrés.

Périmètre : les types d'achat matière de la réception (`PERIMETRE`). Les
étiquettes achetées en négoce, les frais (`FR`) et les pièces détachées ne
sont pas des matières et n'apparaissent pas ici.

Lecture seule des deux côtés.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any, Dict, List, Optional

from app.services import reception_rvgi as rr
from app.services import stock_compare as sc

_SQL = """
    SELECT c.numero, c.ligne, c.lpos, c.type AS type_code,
           c.code1, c.code2, c.code3, c.des1, c.qte,
           c.amjl AS date_livraison, e.amjc AS date_commande,
           e.rs AS fournisseur, e.numfou,
           m.libt2 AS cond_erp,
           COALESCE((SELECT SUM(l.qte) FROM lif_ligne l
                      WHERE l.numero = c.numero AND l.ligne = c.ligne
                        AND l.corbeille = 0), 0) AS recu
      FROM cdf_ligne c
      JOIN cdf_entete e ON e.numero = c.numero AND e.corbeille = 0
      LEFT JOIN mat_mat m ON m.code1 = c.code1 AND m.code2 = c.code2
                         AND m.type = c.type - 2 AND m.corbeille = 0
     WHERE c.corbeille = 0
       AND c.lpos IN (0, 1)
       AND c.type IN (%s)
     ORDER BY c.amjl, c.numero, c.ligne
"""


def _jour(v: Any) -> Optional[str]:
    s = str(v or "").strip()[:10]
    return s or None


def _tubes(quantite: Optional[float], matiere: Dict[str, Any]) -> Optional[int]:
    """Un mandrin se commande à la palette mais se compte en tubes."""
    if quantite is None or (matiere.get("categorie") or "").strip().lower() != "mandrin":
        return None
    try:
        upp = float(matiere.get("unites_par_palette") or 0)
    except (TypeError, ValueError):
        return None
    return round(quantite * upp) if upp > 0 else None


def commandes_en_cours(conn: sqlite3.Connection, conn_erp=None,
                       aujourd_hui: Optional[str] = None) -> Dict[str, Any]:
    """Les lignes de commande fournisseur non soldées, rattachées à MyStock.

    Renvoie {disponible, motif, lignes[], par_matiere{}}. `par_matiere` résume
    chaque matière pour la liste : nombre de lignes, prochaine livraison, et
    reste à recevoir par laize. Sans miroir RVGI, `disponible` est faux : une
    liste vide se lirait « rien en commande ».
    """
    if conn_erp is None:
        from app.services import erp_mirror as miroir
        try:
            with miroir.get_erp_db() as c:
                return commandes_en_cours(conn, c, aujourd_hui)
        except Exception as e:  # miroir absent
            return {"disponible": False, "motif": str(e) or "Miroir RVGI indisponible.",
                    "lignes": [], "par_matiere": {}}

    from app.services import erp_mirror as miroir
    presentes = miroir.tables_presentes(conn_erp)
    manquantes = [t for t in ("cdf_ligne", "cdf_entete", "lif_ligne", "mat_mat") if t not in presentes]
    if manquantes:
        return {"disponible": False,
                "motif": "Tables absentes du miroir RVGI : %s." % ", ".join(manquantes),
                "lignes": [], "par_matiere": {}}

    jour = aujourd_hui or date.today().isoformat()
    types = ",".join(str(t) for t in sorted(rr.PERIMETRE))
    appar = rr._appariements(conn)
    par_id = {m["id"]: m for m in rr._matieres(conn)}
    ml_var = rr.ml_variantes(conn)

    lignes: List[Dict[str, Any]] = []
    for r in conn_erp.execute(_SQL % types).fetchall():
        reste_rvgi = float(r["qte"] or 0) - float(r["recu"] or 0)
        if reste_rvgi <= 0:
            continue
        type_code = int(r["type_code"])
        cle = (str(r["code1"]), str(r["code2"]), type_code)
        mid = appar.get(cle)
        matiere = par_id.get(mid) if mid else None
        unite = None
        quantite = None
        if matiere:
            conv = rr.convertir(type_code, reste_rvgi, matiere, r["cond_erp"], ml_var.get(cle))
            unite, quantite = conv.get("unite"), conv.get("quantite")
        perimetre = rr.perimetre_de(type_code)
        bobine = unite == "bobine" or bool(
            perimetre and rr.UNITE_GESTION.get(perimetre[0]) == "bobine")
        dl = _jour(r["date_livraison"])
        lignes.append({
            "matiere_id": mid if matiere else None,
            "matiere": (matiere.get("designation") or matiere.get("reference")) if matiere else None,
            "categorie": matiere.get("categorie") if matiere else None,
            "article": "%s/%s" % (r["code1"], r["code2"]),
            "libelle_rvgi": (r["des1"] or "").strip() or None,
            "commande": r["numero"],
            "ligne": r["ligne"],
            "partielle": int(r["lpos"] or 0) == 1,
            "fournisseur": (r["fournisseur"] or "").strip() or None,
            "date_commande": _jour(r["date_commande"]),
            "date_livraison": dl,
            "en_retard": bool(dl and dl < jour),
            "laize_mm": sc._laize(r["code3"]) if bobine else None,
            "metres": round(reste_rvgi, 1) if bobine else None,
            "quantite": round(quantite, 2) if quantite is not None else None,
            "unite": unite,
            "tubes": _tubes(quantite, matiere) if matiere else None,
        })

    par_matiere: Dict[int, Dict[str, Any]] = {}
    for l in lignes:
        mid = l["matiere_id"]
        if mid is None:
            continue
        p = par_matiere.setdefault(mid, {"nb": 0, "prochaine": None, "en_retard": False,
                                         "quantite": 0.0, "unite": l["unite"], "par_laize": {}})
        p["nb"] += 1
        if l["date_livraison"] and (p["prochaine"] is None or l["date_livraison"] < p["prochaine"]):
            p["prochaine"] = l["date_livraison"]
        p["en_retard"] = p["en_retard"] or l["en_retard"]
        if l["quantite"] is not None:
            p["quantite"] = round(p["quantite"] + l["quantite"], 2)
        if l["laize_mm"]:
            k = str(int(round(l["laize_mm"])))
            z = p["par_laize"].setdefault(k, {"quantite": 0.0, "metres": 0.0, "prochaine": None})
            if l["quantite"] is not None:
                z["quantite"] = round(z["quantite"] + l["quantite"], 2)
            z["metres"] = round(z["metres"] + (l["metres"] or 0), 1)
            if l["date_livraison"] and (z["prochaine"] is None or l["date_livraison"] < z["prochaine"]):
                z["prochaine"] = l["date_livraison"]

    return {"disponible": True, "motif": None, "lignes": lignes,
            "par_matiere": {str(k): v for k, v in par_matiere.items()}}
