"""
SIFA — « Vérifier le calcul » : la marge d'un dossier, posée ligne par ligne.

POURQUOI CE MODULE EXISTE. La fiche rentabilité donnait des résultats (marge
brute, coût horaire) sans montrer de quoi ils sont faits : pour contrôler un
chiffre il fallait rouvrir l'Excel, RVGI et MyStock chacun de son côté (retour
du 25/12/2026). Ici, chaque ligne de la soustraction porte sa valeur au devis,
sa valeur réelle, et l'endroit où l'une et l'autre ont été lues.

CE MODULE NE CALCULE RIEN DE NOUVEAU. Il met en forme les nombres dont
`rentabilite_reel` s'est servi. Un test garde l'égalité : la somme des lignes
retombe sur la marge brute de la fiche. Un second calcul, même juste, ferait un
troisième chiffre pour le même dossier.

NATURE D'UN CHIFFRE RÉEL :
- « mesure » : lu sur une facture, un mouvement de stock, une saisie ;
- « estime » : déduit (prix d'une autre facture, métrage × prix du devis) ;
- « devis »  : pas mesuré, repris du devis. Il ne prouve rien : un écart sur ce
  poste est invisible, et l'écran doit le dire.
"""
from __future__ import annotations

from typing import Optional

# (clé du chiffrage, clé du réel, libellé) dans l'ordre de la soustraction.
POSTES = (
    ("cout_matiere", "matiere", "Matière"),
    ("cout_encre", "encre", "Encre"),
    ("cout_cliche", "cliche", "Cliché"),
    ("cout_outil", "outil", "Outil"),
    ("cout_emballage", "emballage", "Emballage"),
    ("cout_transport", "transport", "Transport"),
)

# Unités de vente RVGI (table fic_uv) dont le prix se lit autrement que « à l'unité ».
UNITES_FACTURE = {"11": "le mille", "1": "le carton", "5": "la bobine", "14": "le rouleau"}


def _f(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _n(v, dec=0) -> str:
    return f"{_f(v):,.{dec}f}".replace(",", " ").replace(".", ",")


def facture_en_clair(lignes: list[dict]) -> list[dict]:
    return [{"numero": str(l.get("numero") or ""), "date": l.get("date_facture"),
             "commande": str(l.get("livno") or ""),
             "article": "/".join(str(l.get(c) or "").strip() for c in ("code1", "code2")).strip("/"),
             "designation": str(l.get("des1") or "").strip(),
             "qte": _f(l.get("qte")), "prix": _f(l.get("pun")),
             "unite": UNITES_FACTURE.get(str(l.get("cuv") or "").strip(), "l'unité"),
             "montant": round(_f(l.get("htn")), 2)} for l in lignes or []]


def temps_par_dossier(dossiers: list[str], lire) -> list[dict]:
    """Une ligne par numéro de dossier saisi. `lire([no])` rend ses temps."""
    out = []
    for no in dossiers:
        s = lire([no])
        out.append({"dossier": no, **{c: round(_f(s.get(c)), 2) for c in (
            "temps_calage_mn", "temps_production_mn", "temps_arret_mn", "temps_nettoyage_mn",
            "duree_totale_mn", "metrage_ml", "qte_etiquettes")}})
    return out


def recap_production(conn, dossiers: list[str], estimees: list[dict]) -> dict:
    """Le bref de la production : qui, quand, combien de temps, quels arrêts.

    Un passage = un début (01) à une fin (89) par un opérateur. Mêmes chiffres
    que MyProd : c'est son code qui les calcule."""
    from app.routers.besoins_matieres import _saisies_dossier
    from app.services import dossier_stats
    passages, arrets, presents, reste = [], {}, [], list(estimees or [])
    for no in dossiers:
        lignes = _saisies_dossier(conn, no)
        if not lignes:
            continue
        presents.append(no)
        temps = [t for t in dossier_stats.compute_dossier_times([dict(r) for r in lignes])
                 if str(t.get("no_dossier") or "").strip() == str(no).strip()]
        for t in dossier_stats._enrich_metrage(lignes, temps):
            jour, qte = str(t.get("debut_ts") or "")[:10], _f(t.get("etiquettes"))
            fin = str(t.get("fin_ts") or "")[:10]
            faux = next((e for e in reste if e["dossier"] == no and e["date"] in (jour, fin)
                         and abs(e["qte"] - qte) < 1), None)
            if faux:
                reste.remove(faux)
            passages.append({
                "dossier": no, "debut": str(t.get("debut_ts") or "")[:16], "fin": str(t.get("fin_ts") or "")[:16],
                "machine": t.get("machine") or "", "operateur": dossier_stats._clean_operateur(str(t.get("operateur") or "?")),
                "calage_mn": round(_f(t.get("temps_calage_min")), 1), "production_mn": round(_f(t.get("temps_prod_min")), 1),
                "arret_mn": round(_f(t.get("temps_arret_min")), 1), "nettoyage_mn": round(_f(t.get("temps_nettoyage_min")), 1),
                "duree_mn": round(_f(t.get("temps_total_calage_min")) or _f(t.get("temps_total_min")), 1),
                "metrage_ml": round(_f(t.get("metrage_m"))), "qte": round(qte, 1),
                "estime": faux["estime"] if faux else None})
        for o in dossier_stats._by_operation(lignes):
            # Tout ce qui n'est ni calage, ni production, ni pointage : une
            # intervention technique immobilise la machine autant qu'un arrêt.
            if o["category"] not in ("calage", "production", "personnel") and _f(o["minutes"]) >= 1:
                nom = str(o["label"]).split(" - ", 1)[-1]
                a = arrets.setdefault(nom, {"libelle": nom, "minutes": 0.0, "fois": 0, "commentaires": []})
                a["commentaires"] += [c for c in dict.fromkeys(
                    str(l.get("commentaire") or "").strip() for l in lignes
                    if str(l.get("operation_code") or "").strip() == o["code"]) if c and c not in a["commentaires"]]
                a["minutes"] += _f(o["minutes"])
                a["fois"] += int(o["count"])
    passages.sort(key=lambda p: p["debut"])
    return {"dossiers": presents, "passages": passages,
            "arrets": sorted(({**a, "minutes": round(a["minutes"], 1)} for a in arrets.values()), key=lambda a: -a["minutes"])}


def construire(*, valeurs: dict, ramene: dict, sources: dict, k: float, qte_devis: float, qte_prod: float,
               laize_devis, prix_m2_devis, prix_vente: float, source_pv: str, nature_pv: str,
               surface_m2: float, prix_m2: float, source_matiere: str, matiere_mesuree: bool,
               matiere_stock: float, surface_stock, surface_compteur, annexes: dict, mesures: set,
               prorata: float, duree_mn: float, palier: Optional[dict] = None,
               quantite: Optional[dict] = None, poids: Optional[dict] = None) -> dict:
    """Les lignes « prix de vente − coûts = marge ÷ heures », devis et réel.

    `poids` : pas de devis fiable, les postes non mesurés sont estimés à leur
    part habituelle du prix de vente (`rentabilite_sans_devis`)."""
    def cote_devis(cle):
        lu = valeurs.get(cle)
        return {"devis": None if ramene.get(cle) is None else round(_f(ramene[cle]), 2),
                "devis_lu": None if (k == 1.0 or lu is None) else round(_f(lu), 2),
                "cellule": sources.get(cle) or ""}

    lignes = [{"cle": "prix_vente", "libelle": "Prix de vente", "signe": "", **cote_devis("prix_vente"),
               "devis_detail": "", "reel": round(prix_vente, 2), "nature": nature_pv, "source": source_pv}]
    couts_d = couts_r = 0.0
    for cle, court, libelle in POSTES:
        if court == "matiere":
            brut, nature = surface_m2 * prix_m2, "mesure" if matiere_mesuree else "estime"
            source = f"{_n(surface_m2)} m² × {_n(prix_m2, 4)} €/m² · {source_matiere}"
        else:
            brut = _f(annexes.get(court))
            nature = "mesure" if court in mesures else "devis"
            source = {"emballage": "sorties MyStock", "transport": "prix retenu MyExpé"}.get(court, "") \
                if nature == "mesure" else "non mesuré"
            if poids is not None and nature == "devis":
                nature = "estime"
                source = f"non mesuré · {_n((poids.get(court) or (0, 0, 0))[1] * 100, 1)} % du prix, la moyenne des devis"
        ligne = {"cle": cle, "libelle": libelle, "signe": "−", **cote_devis(cle), "devis_detail": "",
                 "reel": round(brut * prorata, 2), "nature": nature, "source": source}
        if court == "matiere" and laize_devis and prix_m2_devis and valeurs.get("metrage_total_ml"):
            ligne["devis_detail"] = (f"{_n(valeurs['metrage_total_ml'])} ml × {_n(laize_devis)} mm "
                                     f"× {_n(prix_m2_devis, 4)} €/m²")
        couts_d += _f(ramene.get(cle))
        couts_r += brut * prorata
        lignes.append(ligne)

    pv_d = _f(ramene.get("prix_vente"))
    mb_d, mb_r = pv_d - couts_d, prix_vente - couts_r
    h_d, h_r = _f(ramene.get("temps_total_mn")) / 60.0, duree_mn / 60.0 * prorata

    def total(cle, libelle, unite, d, r, cellule="", dec=0, **plus):
        return {"cle": cle, "libelle": libelle, "signe": "=", "unite": unite, "decimales": dec,
                "devis": None if d is None else round(d, 2), "devis_lu": None, "cellule": cellule,
                "devis_detail": "", "reel": None if r is None else round(r, 2), "nature": "", "source": "", **plus}

    lignes += [
        total("marge_brute", "Marge brute", "€", mb_d if poids is None else None, mb_r, sources.get("marge_brute") or ""),
        total("mb_pct", "Marge brute en % du prix", "%", mb_d / pv_d * 100 if pv_d else None,
              mb_r / prix_vente * 100 if prix_vente else None, dec=1),
        total("heures", "Heures machine", "h", h_d or None, h_r or None, sources.get("temps_total_mn") or "",
              dec=1, signe="÷", nature="mesure" if h_r else "", source="saisies MyProd" if h_r else "aucun temps saisi"),
        total("cout_horaire", "Marge par heure machine", "€/h", mb_d / h_d if h_d else None,
              mb_r / h_r if h_r else None),
    ]
    notes = []
    if palier:
        au_mille = _f(valeurs.get("prix_vente")) / qte_devis * 1000.0 if qte_devis else 0.0
        lignes[0]["devis_detail"] = f"{_n(palier['prix_mille'], 2)} €/mille au lieu de {_n(au_mille, 2)}"
        notes.append(f"Prix du devis : {_n(palier['prix_mille'], 2)} €/mille, celui de {_n(palier['quantite'])} ex "
                     f"({palier['raison']}). Les calculs de l'Excel sont faits à {_n(au_mille, 2)} €/mille pour "
                     f"{_n(qte_devis)} ex.")
    for e in (quantite or {}).get("estimees") or []:
        saisi = _n(e["qte"], 0 if float(e["qte"]).is_integer() else 1)
        source = (f"saisis sans doute en {e['unite']}" if e.get("unite") else "d'après le compteur et les poses du devis")
        notes.append(f"Quantité : {saisi} ex saisis pour {_n(_f(e['ml']))} m, impossible. "
                     f"{_n(e['estime'])} ex retenus, {source}.")
    if (quantite or {}).get("cumuls"):
        notes.append(f"Quantité : {_n(quantite['qte'])} ex retenus. Les saisies additionnées donnent "
                     f"{_n(quantite['saisie'])} ex, une fin de production portant le total du dossier.")
    if k != 1.0:
        notes.append(f"Devis chiffré pour {_n(qte_devis)} ex, dossier de {_n(qte_prod)} ex : les montants du devis "
                     f"sont multipliés par {_n(k, 3)}. Le montant lu dans l'Excel est au survol.")
    if prorata < 0.999:
        notes.append(f"Commande facturée à {_n(prorata * 100)} % : coûts et heures réels ramenés à cette part.")
    if surface_stock and surface_compteur:
        notes.append(f"Surface : {_n(surface_stock)} m² sortis de MyStock, {_n(surface_compteur)} m² au compteur ; "
                     f"le calcul retient {_n(surface_m2)} m².")
    if matiere_mesuree and surface_stock:
        notes.append(f"Prix au m² : {_n(matiere_stock)} € de matières sorties ÷ {_n(surface_stock)} m² "
                     f"= {_n(prix_m2, 4)} €/m².")
    repris = [l["libelle"].lower() for l in lignes if l["nature"] == "devis" and l["reel"]]
    if repris:
        notes.append("Repris du devis faute de mesure : " + ", ".join(repris) + ". Un écart sur ces postes ne se voit pas.")
    return {"lignes": lignes, "notes": notes}
