"""
Consommations d'un OF proposées depuis les saisies de production (11/12/2026).

Le retour de prod de l'OF (cases vertes, `consommation_…`) est saisi par l'ADV
à la fin du dossier. Une partie est déjà dans MySifa : à chaque fin de
production (89), l'opérateur saisit la quantité produite et le compteur
métrique. Ce service en tire une PROPOSITION ; l'écran la montre, l'ADV la
reprend d'un clic, la relit, puis coche « Terminé ». Rien n'est écrit ici.

- Quantité d'étiquettes : somme des `quantite_traitee` des 89 des dossiers de
  l'OF. Chaque 89 porte ce qui a été produit depuis le 01 de son cycle (vérifié
  le 11/12/2026 : Marché 772, six fins, 7 313 250 pour 7 043 750 à l'OF).
- Métrage : par cycle, compteur de fin moins dernier compteur de début du même
  dossier, comme `dossier_stats._enrich_metrage` (même règle, même repli sur
  l'ancien emplacement des compteurs). Une annulation (90) compte : la matière
  est consommée. Sans compteur de début connu, le cycle ne compte pas.
- Bobines, cartons, tubes, mandrins : saisis nulle part, jamais proposés.

Un dossier qui porte un autre OF que celui-ci ne propose rien : sa production
ne se partage pas entre les OF sans qu'un humain le décide.
"""
from typing import Any, Dict, List, Optional


def _num(v: Any) -> Optional[float]:
    try:
        return None if v is None or str(v).strip() == "" else float(v)
    except (TypeError, ValueError):
        return None


def _compteur(r: dict, *champs: str) -> Optional[float]:
    for c in champs:
        v = _num(r.get(c))
        if v is not None:
            return v
    return None


def _dossiers(conn, of_id: int) -> List[dict]:
    rows = conn.execute(
        """SELECT pe.id, pe.reference, pe.of_import_id
             FROM planning_entries pe
            WHERE pe.of_import_id = ?
               OR pe.id IN (SELECT l.planning_entry_id FROM planning_of_links l
                             WHERE l.of_import_id = ?)""",
        (of_id, of_id),
    ).fetchall()
    return [dict(r) for r in rows]


def _autres_of(conn, pe_id: int, of_id: int) -> bool:
    r = conn.execute(
        """SELECT 1 FROM planning_entries WHERE id = ? AND of_import_id IS NOT NULL
                                             AND of_import_id <> ?
           UNION
           SELECT 1 FROM planning_of_links WHERE planning_entry_id = ? AND of_import_id <> ?""",
        (pe_id, of_id, pe_id, of_id),
    ).fetchone()
    return bool(r)


def _saisies(conn, dossier: dict) -> List[dict]:
    """Saisies du dossier : celles qui portent son id, plus celles d'avant
    l'id (vides) qui portent sa référence."""
    rows = conn.execute(
        """SELECT id, operation_code, date_operation, quantite_traitee,
                  metrage_total_debut, metrage_prevu, metrage_total_fin, metrage_reel
             FROM production_data
            WHERE COALESCE(est_annule, 0) = 0
              AND (planning_entry_id = ?
                   OR (planning_entry_id IS NULL AND TRIM(COALESCE(?, '')) <> ''
                       AND TRIM(no_dossier) = TRIM(?)))
            ORDER BY date_operation, id""",
        (dossier["id"], dossier.get("reference"), dossier.get("reference")),
    ).fetchall()
    return [dict(r) for r in rows]


def _cumul(saisies: List[dict]) -> Dict[str, Any]:
    qte, metrage, fins, cycles = 0.0, 0.0, 0, 0
    debut: Optional[float] = None
    for r in saisies:
        code = str(r.get("operation_code") or "")
        if code == "01":
            c = _compteur(r, "metrage_total_debut", "metrage_prevu")
            if c is not None:
                debut = c
            continue
        if code not in ("89", "90"):
            continue
        if code == "89":
            fins += 1
            q = _num(r.get("quantite_traitee"))
            if q and q > 0:
                qte += q
        fin = _compteur(r, "metrage_total_fin", "metrage_reel")
        d = _compteur(r, "metrage_total_debut", "metrage_prevu") if code == "90" else None
        d = d if d is not None else debut
        if fin is not None and d is not None:
            metrage += max(0.0, fin - d)
            cycles += 1
    return {"qte": qte, "metrage": metrage, "fins": fins, "cycles": cycles}


def consommations_proposees(conn, of_id: Any) -> Dict[str, Any]:
    """{'valeurs': {colonne: texte}, 'detail': phrase, 'raison': si rien}."""
    vide: Dict[str, Any] = {"valeurs": {}, "detail": "", "raison": ""}
    try:
        oid = int(of_id)
    except (TypeError, ValueError):
        return vide
    dossiers = _dossiers(conn, oid)
    if not dossiers:
        return {**vide, "raison": "Aucun dossier au planning."}
    partages = [d["reference"] for d in dossiers if _autres_of(conn, d["id"], oid)]
    if partages:
        return {**vide, "raison": "Dossier partagé avec un autre OF ("
                + ", ".join(str(p or "?") for p in partages) + ") : à saisir à la main."}
    total = {"qte": 0.0, "metrage": 0.0, "fins": 0, "cycles": 0}
    for d in dossiers:
        c = _cumul(_saisies(conn, d))
        for k in total:
            total[k] += c[k]
    if not total["fins"]:
        return {**vide, "raison": "Aucune fin de production saisie dans MySifa."}
    valeurs: Dict[str, str] = {}
    morceaux = []
    if total["qte"] > 0:
        valeurs["consommation_quantite"] = str(int(round(total["qte"])))
        morceaux.append(f"{total['fins']} fin(s) de production")
    if total["metrage"] > 0:
        valeurs["consommation_metrage_necessaire"] = str(int(round(total["metrage"])))
        morceaux.append(f"{total['cycles']} écart(s) de compteur")
    if not valeurs:
        return {**vide, "raison": "Fins de production sans quantité ni compteur."}
    return {"valeurs": valeurs, "detail": " · ".join(morceaux), "raison": "",
            "ecarts": _ecarts(conn, oid, valeurs)}


# Consommation proposée → théorique de l'OF auquel la comparer.
_THEORIQUE = {"consommation_quantite": ("qte_etiquettes", "étiquettes"),
              "consommation_metrage_necessaire": ("metrage", "métrage")}


def _ecarts(conn, oid: int, valeurs: Dict[str, str]) -> List[str]:
    """Écarts relatifs au-delà de OF_RETOUR_ECART_ALERTE : un 89 mal saisi
    (quantité de la commande entière, compteur recopié) se voit ici."""
    try:
        from config import OF_RETOUR_ECART_ALERTE as seuil
    except Exception:
        seuil = 0.2
    row = conn.execute("SELECT * FROM of_imports WHERE id = ?", (oid,)).fetchone()
    if not row:
        return []
    row = dict(row)
    out = []
    for col, (theo, lib) in _THEORIQUE.items():
        v, t = _num(valeurs.get(col)), _num(row.get(theo))
        if v is None or not t or t <= 0:
            continue
        ecart = (v - t) / t
        if abs(ecart) > seuil:
            out.append(f"{lib} {'+' if ecart > 0 else ''}{round(ecart * 100)} % par rapport à l'OF")
    return out


# ── Saisies passées sous le dossier d'une autre ligne (12/12/2026) ──────────
# Une commande à plusieurs lignes a un OF par ligne, et les dossiers se suivent
# sur la même machine. L'opérateur démarre parfois la mauvaise ligne : les
# saisies d'un dossier portent alors la production d'un autre. Constat 9932170 :
# saisies L1 = 674 000, scan L1 = 952 000, scan L3 = 674 000 ; saisies L3 =
# 864 000. Le scan reprend ce que l'atelier a écrit : c'est lui qui départage.

_CROISE_EGAL = 0.03      # saisies de cet OF ≈ scan d'une autre ligne
_CROISE_PROCHE = 0.10    # scan de cet OF ≈ saisies d'une autre ligne
_CROISE_ECART = 0.10     # en deçà, saisies et scan de cet OF s'accordent


def _numero_commande(numero: Any) -> str:
    import re
    m = re.search(r"\b(99\d{5})\b", str(numero or ""))
    return m.group(1) if m else ""


def _qte_scan(conn, of_id: int) -> Optional[float]:
    try:
        from app.services.of_scan_lecture import scan_de_of, lecture_gardee
        scan = scan_de_of(conn, of_id)
        lue = lecture_gardee(conn, scan["id"]) if scan else None
    except Exception:
        return None
    if not lue or lue.get("erreur"):
        return None
    return _num((lue.get("valeurs") or {}).get("consommation_quantite"))


def _ecart_rel(a: float, b: float) -> float:
    return abs(a - b) / b if b else 1.0


def saisies_croisees(conn, of_id: Any, propose: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Alertes quand les saisies de cet OF collent au scan d'une autre ligne de
    la même commande, ou son scan aux saisies d'une autre ligne. Chacune :
    {'sens': 'ici'|'ailleurs', 'of_id', 'of_numero', 'saisies', 'scan'}.
    Rien sans scan lu sur cet OF, ni quand saisies et scan s'accordent."""
    try:
        oid = int(of_id)
    except (TypeError, ValueError):
        return []
    row = conn.execute("SELECT of_numero FROM of_imports WHERE id = ?", (oid,)).fetchone()
    cmd = _numero_commande(row["of_numero"] if row else "")
    if not cmd:
        return []
    scan = _qte_scan(conn, oid)
    if propose is None:
        propose = consommations_proposees(conn, oid)
    saisies = _num(((propose or {}).get("valeurs") or {}).get("consommation_quantite"))
    if not scan or not saisies or _ecart_rel(saisies, scan) <= _CROISE_ECART:
        return []
    voisins = conn.execute(
        "SELECT id, of_numero FROM of_imports WHERE id <> ? AND of_numero LIKE ?",
        (oid, f"%{cmd}%"),
    ).fetchall()
    ici, ailleurs = None, None
    for v in voisins:
        if _numero_commande(v["of_numero"]) != cmd:
            continue
        s_v = _qte_scan(conn, v["id"])
        if s_v and _ecart_rel(saisies, s_v) <= _CROISE_EGAL:
            e = _ecart_rel(saisies, s_v)
            if ici is None or e < ici[0]:
                ici = (e, {"sens": "ici", "of_id": v["id"], "of_numero": v["of_numero"],
                           "saisies": int(saisies), "scan": int(s_v)})
        p_v = _num(((consommations_proposees(conn, v["id"]) or {}).get("valeurs") or {})
                   .get("consommation_quantite"))
        if p_v and _ecart_rel(p_v, scan) <= _CROISE_PROCHE and _ecart_rel(p_v, scan) < _ecart_rel(saisies, scan):
            e = _ecart_rel(p_v, scan)
            if ailleurs is None or e < ailleurs[0]:
                ailleurs = (e, {"sens": "ailleurs", "of_id": v["id"], "of_numero": v["of_numero"],
                                "saisies": int(p_v), "scan": int(scan)})
    return [x[1] for x in (ici, ailleurs) if x]
