"""Changement de laize en cours de dossier.

Le conducteur passe d'une laize à une autre sans changer de dossier. À la
saisie (code dont `operation_codes.formulaire` vaut « changement_laize »), il
relève le compteur machine et désigne, matière par matière, la laize montée
(table `prod_changements_laize`, une ligne par matière changée).

Rien ne sort du stock à ce moment-là — décision du 07/12/2026 : le déstockage
reste un seul chemin, celui de la clôture (89). C'est lui qui découpe chaque
matière entre ses laizes, au prorata des métrages relevés au compteur.

Comment se calculent les tronçons
---------------------------------
Les saisies du dossier sont lues dans l'ordre, machine par machine. Un début
(01) pose le curseur au compteur de début ; un changement de laize ferme le
tronçon courant à son compteur et change la laize des matières cochées ; une
fin (89) ferme le dernier tronçon. La laize en place au moment d'une fin est
conservée à la reprise (« à reprendre plus tard »).

Seules les machines qui portent un changement de laize comptent : un passage
en repiquage ne déroule pas la matière du dossier imprimé.

Un tronçon qu'on ne peut pas mesurer (compteur de début ou de fin absent) rend
la répartition de la matière incertaine : la ligne n'est alors pas sortie
automatiquement, elle part en réserve et se règle à la relecture.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

FORMULAIRE = "changement_laize"

# Compteur porté par chaque saisie : le début au 01, la fin au 89, le relevé
# intermédiaire ailleurs — même lecture que le contrôle des relevés machine.
_SQL_SAISIES = """
    SELECT p.id, p.date_operation, p.operation_code, trim(p.machine) AS machine,
           CASE WHEN p.operation_code = '01'
                  THEN COALESCE(p.metrage_total_debut, p.metrage_prevu)
                WHEN p.operation_code = '89'
                  THEN COALESCE(p.metrage_total_fin, p.metrage_reel)
                ELSE p.metrage_compteur END AS ctr
      FROM production_data p
     WHERE trim(p.no_dossier) = trim(?)
       AND COALESCE(p.est_annule, 0) = 0
     ORDER BY p.date_operation, p.id
"""


def table_presente(conn) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='prod_changements_laize'"
    ).fetchone() is not None


def codes_formulaire(conn) -> set:
    """Codes opération qui ouvrent le formulaire de changement de laize."""
    try:
        cols = {r[1] for r in conn.execute('PRAGMA table_info("operation_codes")')}
        if "formulaire" not in cols:
            return set()
        return {str(r[0]).strip() for r in conn.execute(
            "SELECT code FROM operation_codes WHERE formulaire = ?", (FORMULAIRE,))}
    except Exception:
        return set()


def changements_du_dossier(conn, no_dossier: str) -> Dict[int, Dict[int, int]]:
    """{saisie_id: {matiere_id: laize_id}} pour les changements non annulés."""
    if not no_dossier or not table_presente(conn):
        return {}
    out: Dict[int, Dict[int, int]] = {}
    for r in conn.execute(
        """SELECT c.saisie_id, c.matiere_id, c.laize_id
             FROM prod_changements_laize c
             JOIN production_data p ON p.id = c.saisie_id
            WHERE trim(p.no_dossier) = trim(?) AND COALESCE(p.est_annule, 0) = 0""",
        (no_dossier,),
    ):
        out.setdefault(int(r["saisie_id"]), {})[int(r["matiere_id"])] = int(r["laize_id"])
    return out


def etat_avant(conn, no_dossier: str, saisie_id: int) -> Dict[int, int]:
    """Laize en place par matière juste avant la saisie `saisie_id`.

    Une matière absente du résultat est encore sur la laize de départ
    (OF, puis fiche technique).
    """
    chg = changements_du_dossier(conn, no_dossier)
    if not chg:
        return {}
    etat: Dict[int, int] = {}
    for r in conn.execute(_SQL_SAISIES, (no_dossier,)).fetchall():
        if int(r["id"]) == int(saisie_id):
            break
        etat.update(chg.get(int(r["id"]), {}))
    return etat


def troncons(conn, no_dossier: str) -> Dict[str, Any]:
    """Métrage déroulé par matière et par laize.

    Rend {"matieres": {matiere_id: {laize_id|None: metres}}, "incomplet": bool,
    "changements": n}. La clé None désigne la laize de départ du dossier.
    `incomplet` signale un tronçon non mesurable sur une machine concernée.
    """
    chg = changements_du_dossier(conn, no_dossier)
    if not chg:
        return {"matieres": {}, "incomplet": False, "changements": 0}
    rows = [dict(r) for r in conn.execute(_SQL_SAISIES, (no_dossier,)).fetchall()]
    machines = {r["machine"] for r in rows if int(r["id"]) in chg}
    matieres = {m for c in chg.values() for m in c}

    # (metres, etat) par tronçon, l'état étant figé au moment du tronçon.
    segments: List[tuple] = []
    incomplet = False
    for machine in machines:
        etat: Dict[int, int] = {}
        curseur: Optional[float] = None
        ouvert = False
        for r in rows:
            if r["machine"] != machine:
                continue
            code = str(r["operation_code"] or "").strip()
            ctr = float(r["ctr"]) if r["ctr"] is not None else None
            if code == "01":
                ouvert, curseur = True, ctr
                if ctr is None:
                    incomplet = True
                continue
            est_chgt = int(r["id"]) in chg
            if est_chgt or code == "89":
                if ouvert and curseur is not None and ctr is not None:
                    segments.append((max(0.0, ctr - curseur), dict(etat)))
                elif ouvert:
                    incomplet = True
                curseur = ctr
            if est_chgt:
                etat.update(chg[int(r["id"])])
            if code == "89":
                ouvert, curseur = False, None
        # Laize en place reportée d'un passage à l'autre : `etat` n'est pas
        # réinitialisé au 01 suivant (reprise sur la dernière laize saisie).

    par_matiere: Dict[int, Dict[Optional[int], float]] = {}
    for m in matieres:
        d: Dict[Optional[int], float] = {}
        for metres, etat in segments:
            cle = etat.get(m)
            d[cle] = d.get(cle, 0.0) + metres
        par_matiere[m] = d
    return {"matieres": par_matiere, "incomplet": incomplet, "changements": len(chg)}


def _laize_mm(laizes: list, laize_id) -> Optional[float]:
    for l in laizes or []:
        if l.get("laize_id") == laize_id:
            try:
                return float(l.get("valeur_mm"))
            except (TypeError, ValueError):
                return None
    return None


def _n(v) -> str:
    return f"{int(round(v)):,}".replace(",", " ")


def repartir_lignes(conn, no_dossier: str, lignes: list) -> list:
    """Découpe chaque ligne en bobine d'une matière changée en une ligne par laize.

    Les quantités (besoin et quantité de stock) sont réparties au prorata des
    métrages des tronçons : la consommation totale de la matière ne bouge pas,
    seule sa ventilation entre laizes change. Une ligne dont la répartition
    est incertaine reste entière mais n'est plus sortie automatiquement.
    """
    t = troncons(conn, no_dossier)
    if not t["matieres"]:
        return lignes
    out = []
    for li in lignes:
        mid = li.get("matiere_id")
        pieces = t["matieres"].get(int(mid)) if (mid and li.get("laizee")) else None
        if not pieces:
            out.append(li)
            continue
        depart = li.get("laize_id")
        regroupe: Dict[Optional[int], float] = {}
        for lid, metres in pieces.items():
            cle = depart if lid is None else lid
            regroupe[cle] = regroupe.get(cle, 0.0) + metres
        total = sum(regroupe.values())
        if t["incomplet"] or total <= 0:
            li = dict(li)
            li["destockable"] = False
            li["manque"] = list(li.get("manque") or []) + [
                "Changement de laize en cours de dossier : compteur manquant, "
                "répartition entre laizes à faire à la relecture"]
            out.append(li)
            continue
        regroupe = {k: v for k, v in regroupe.items() if v > 0}
        for lid, metres in sorted(regroupe.items(), key=lambda kv: -kv[1]):
            part = metres / total
            n = dict(li)
            n["laize_id"] = lid
            n["changement_laize"] = {"metres": round(metres, 1), "part": round(part, 4),
                                     "laize_mm": _laize_mm(li.get("laizes"), lid)}
            for k in ("besoin", "quantite"):
                if li.get(k) is not None:
                    n[k] = round(float(li[k]) * part, 6)
            stock = next((l.get("stock") for l in li.get("laizes") or []
                          if l.get("laize_id") == lid), None)
            n["stock_actuel"] = round(float(stock), 4) if stock is not None else None
            mm = n["changement_laize"]["laize_mm"]
            n["detail"] = "%s m sur laize %s (changement de laize)" % (
                _n(metres), ("%g mm" % mm) if mm else "à choisir")
            manque = [m for m in (li.get("manque") or []) if not m.startswith("Laize du dossier")]
            if lid is None:
                manque.append("Laize de départ du dossier absente des laizes de cette matière — à choisir")
            n["manque"] = manque
            # Une ligne neutralisée (glassine d'un complexe…) le reste.
            neutralisee = bool(li.get("facultative")) and not li.get("destockable")
            n["destockable"] = (li.get("quantite") is not None and lid is not None
                                and not neutralisee)
            out.append(n)
    return out


def libelle(conn, changes: List[Dict[str, Any]]) -> str:
    """« Laize 330 → 250 mm · REF » pour le commentaire de la saisie."""
    morceaux = []
    for c in changes:
        avant = c.get("laize_avant_mm")
        apres = c.get("laize_mm")
        ref = c.get("reference") or ""
        fl = ("%g → %g mm" % (avant, apres)) if (avant and apres) else ("%g mm" % apres if apres else "?")
        morceaux.append(("Laize %s · %s" % (fl, ref)).strip(" ·"))
    return " ; ".join(morceaux)
