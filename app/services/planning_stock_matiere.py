"""Planning › Stock matière : le stock libre de chaque bobine au fil du planning.

Besoin du responsable industriel (décembre 2026) : en construisant le planning,
savoir si la bobine d'un dossier sera encore en stock QUAND il passera, une
fois servis tous les dossiers placés avant lui, toutes machines confondues.

Rien n'est recalculé ici à part la projection elle-même :
- le besoin d'un dossier (métrage, laize, matière) est celui de Besoins
  matières (`_compute_besoins_dossier`), au mètre près ;
- le stock est celui de MyStock, en bobines par laize, converti en mètres
  avec le métrage par bobine de la matière, comme dans Besoins matières ;
- le prix est le coût rendu au m² de la déclinaison, celui de la fiche
  Coûts matières (`compute_material_price_per_m2`).

Seules les bobines (frontal, complexe, glassine) sont projetées : ce sont
elles qui se choisissent par laize et qui font décaler un dossier.

Les achats à venir (commandes fournisseurs ouvertes, miroir RVGI) sont
MONTRÉS à côté du stock, jamais ajoutés à la projection : une date de
livraison fournisseur glisse trop souvent (relevé du 07/12/2026 : plus de la
moitié des lignes ouvertes ont leur date dépassée) pour qu'une jauge verte
repose dessus.
"""
from __future__ import annotations

import logging
import os
import re
import unicodedata
from datetime import date, timedelta
from typing import Optional

from app.routers import besoins_matieres as _bm
from app.routers.stock import stock_config_float
from app.services import mystock_prix

_log = logging.getLogger(__name__)

KINDS = ("support", "glassine")
LIBELLE_KIND = {"support": "Frontal", "glassine": "Glassine"}

# États d'une ligne, du meilleur au pire. Le front en tire la couleur.
OK, JUSTE, MANQUE = "ok", "juste", "manque"
INCONNU, INCALCULABLE, NON_ASSOCIEE, SANS_LAIZE = (
    "stock_inconnu", "incalculable", "non_associee", "sans_laize")


def _f(v) -> Optional[float]:
    try:
        return float(v) if v is not None and v != "" else None
    except (TypeError, ValueError):
        return None


def cle(matiere_id, laize_mm) -> str:
    """Clé texte (matière, laize) : la même côté serveur et côté page."""
    return f"{int(matiere_id)}|{round(float(laize_mm), 1):g}"


def _sans_accents(v) -> str:
    t = unicodedata.normalize("NFD", str(v or "").lower())
    return "".join(ch for ch in t if not unicodedata.combining(ch))


def stocks_bobines(conn) -> dict:
    """Stock MyStock des matières laizées, par (matière, laize).

    { cle: {matiere_id, laize_id, laize_mm, bobines, ml_bobine, stock_ml,
            emplacements: [{emplacement, bobines}]} }
    `stock_ml` vaut None quand des bobines sont là mais que la matière n'a pas
    de métrage par bobine : on ne sait pas les convertir, on ne devine pas.
    """
    out: dict = {}
    for r in conn.execute(
        """SELECT s.matiere_id, s.laize_id, l.valeur_mm, s.quantite,
                  mp.metres_lineaires_par_bobine AS ml
             FROM mp_stock_laize s
             JOIN mp_laizes l ON l.id = s.laize_id
             JOIN matieres_premieres mp ON mp.id = s.matiere_id
            WHERE COALESCE(mp.actif, 1) = 1"""
    ).fetchall():
        if r["valeur_mm"] is None:
            continue
        bob = _f(r["quantite"]) or 0.0
        ml = _f(r["ml"])
        out[cle(r["matiere_id"], r["valeur_mm"])] = {
            "matiere_id": int(r["matiere_id"]),
            "laize_id": int(r["laize_id"]),
            "laize_mm": float(r["valeur_mm"]),
            "bobines": bob,
            "ml_bobine": ml,
            "stock_ml": (bob * ml) if ml else (0.0 if bob == 0 else None),
            "emplacements": [],
        }
    try:
        rows = conn.execute(
            """SELECT e.matiere_id, l.valeur_mm, e.emplacement, e.quantite
                 FROM mp_emplacements e JOIN mp_laizes l ON l.id = e.laize_id
                WHERE e.quantite > 0
                ORDER BY e.emplacement"""
        ).fetchall()
    except Exception:  # base non migrée : pas d'emplacements, le reste est servi
        rows = []
    for r in rows:
        st = out.get(cle(r["matiere_id"], r["valeur_mm"]))
        if st is not None:
            st["emplacements"].append(
                {"emplacement": r["emplacement"], "bobines": _f(r["quantite"]) or 0.0})
    return out


def _etat(apres: float, ml_bobine: Optional[float]) -> str:
    if apres < -0.5:
        return MANQUE
    if ml_bobine and apres < ml_bobine:
        return JUSTE
    return OK


def projeter(conn) -> dict:
    """Stock libre de chaque bobine après chaque dossier du planning.

    Les dossiers en attente et en cours sont servis dans l'ordre du planning
    (début prévu, toutes machines), chacun puisant dans le stock laissé par
    ceux d'avant. Un dossier déjà déstocké n'est plus compté : sa matière est
    déjà sortie du stock.
    """
    mapping = _bm._load_mapping(conn)
    perte = stock_config_float(conn, "mandrin_perte_coupe_pct")
    pes = _bm._load_dossiers(conn)
    laize_planning = {int(r["id"]): _f(r["laize"]) for r in conn.execute(
        "SELECT id, laize FROM planning_entries WHERE statut IN ('attente', 'en_cours')")}
    stocks = stocks_bobines(conn)
    restant: dict = {}
    dossiers: dict = {}
    ordre: list = []

    for pe in pes:
        # Tous les dossiers à venir sont rendus (retour du 07/12/2026 : l'onglet
        # Dossiers du panneau Matière les liste tous). Ceux qui ne consomment
        # rien de suivi portent la raison dans `sans_matiere` et aucune ligne :
        # la jauge du planning les ignore comme avant.
        deja = (pe.get("destockage") or "") == "done"
        # Ce qui manque pour calculer un métrage (retour du 07/12/2026 :
        # « métrage non calculable » ne disait pas quoi aller chercher).
        a_of, a_fiche = bool(pe.get("of_import_id")), bool(pe.get("ft_id"))
        manque_doc = ("manque fiche et OF" if not (a_of or a_fiche)
                      else "manque OF" if not a_of
                      else "manque fiche technique" if not a_fiche else None)
        lignes = []
        for b in ([] if deja else _bm._compute_besoins_dossier(pe, mapping, perte)):
            if b["kind"] not in KINDS:
                continue
            mid = b.get("matiere_id")
            # La laize est celle du planning, celle que la tuile affiche et que
            # le responsable choisit. Besoins matières lit l'OF puis la fiche
            # technique : quand l'OF n'en porte pas (la moitié des dossiers en
            # décembre 2026), la fiche donne souvent une autre laize, et la
            # jauge parlait d'une autre bobine que la tuile. Le métrage, lui,
            # ne dépend pas de la laize.
            lz = laize_planning.get(int(pe["id"])) or _f(b.get("laize_mm"))
            ligne = {
                "kind": b["kind"],
                "libelle": LIBELLE_KIND.get(b["kind"], b["kind"]),
                "matiere_id": mid,
                "matiere": b.get("matiere_designation") or b.get("source_value"),
                "reference": b.get("matiere_ref"),
                # Texte lu sur l'OF ou la fiche : clé de la correspondance à
                # créer quand la matière n'est pas associée.
                "source_value": b.get("source_value"),
                "laize_mm": lz,
                "besoin": b.get("quantite"),
                "cle": None, "avant": None, "apres": None, "ml_bobine": None,
            }
            if not b.get("mapped") or not mid:
                ligne["etat"] = NON_ASSOCIEE
            elif not b.get("calculable"):
                ligne["etat"] = INCALCULABLE
                if manque_doc:
                    ligne["raison"] = manque_doc
            elif not lz:
                ligne["etat"] = SANS_LAIZE
            else:
                k = cle(mid, lz)
                st = stocks.get(k)
                ml = (st or {}).get("ml_bobine") or _f(
                    (mapping.get(("id", int(mid))) or {}).get("metres_lineaires_par_bobine"))
                if k not in restant:
                    restant[k] = st["stock_ml"] if st else 0.0
                    if k not in stocks:
                        # Laize jamais rentrée en stock : zéro bobine, zéro mètre.
                        stocks[k] = {"matiere_id": int(mid), "laize_id": None,
                                     "laize_mm": lz, "bobines": 0.0, "ml_bobine": ml,
                                     "stock_ml": 0.0, "emplacements": []}
                ligne.update(cle=k, ml_bobine=ml)
                avant = restant[k]
                if avant is None:
                    ligne["etat"] = INCONNU
                else:
                    apres = avant - float(b["quantite"])
                    restant[k] = apres
                    ligne.update(avant=round(avant, 1), apres=round(apres, 1),
                                 etat=_etat(apres, ml))
            lignes.append(ligne)
        eid = int(pe["id"])
        ordre.append(eid)
        dossiers[str(eid)] = {
            "id": eid,
            "machine_id": pe.get("machine_id"),
            "machine": pe.get("machine_nom"),
            "reference": pe.get("numero_of") or pe.get("reference"),
            "client": pe.get("client"),
            "statut": pe.get("statut"),
            "planned_start": pe.get("planned_start"),
            "lignes": lignes,
            "sans_matiere": None if lignes else (
                "déjà déstocké" if deja
                else "poste sans matière" if pe.get("poste_sans_matiere")
                else manque_doc or "aucune bobine lue"),
        }
    return {"dossiers": dossiers, "ordre": ordre, "stocks": stocks}


# ── Achats à venir (commandes fournisseurs RVGI) ────────────────────────

# Types de ligne d'achat RVGI qui sont des bobines : complexe, glassine,
# vélin, couché, thermique, synthétique (`reception_rvgi.PERIMETRE`, régime
# « attente »). `cdf_ligne.code3` y porte la laize en mm.
TYPES_BOBINE = (3, 4, 5, 6, 7, 8)

# Même lecture que le TDB Achats (`erp_tdb.JOURS_DORMANT`) : une ligne dont la
# livraison est dépassée depuis plus longtemps n'est plus un retard sur lequel
# compter, c'est une ligne que personne n'a fermée. Comptée à part.
JOURS_DORMANT = 90

# Ligne ouverte : « en cours », ou « partielle » déjà entamée par une
# réception (la partielle sans réception est un vieux reliquat, cf. le carnet
# ADV). Le reste à recevoir est la quantité commandée moins les réceptions,
# en mètres linéaires (`lif_ligne.qte`, cf. reception_rvgi).
_SQL_ACHATS = """
    SELECT l.numero, l.ligne, l.code1, l.code2, l.code3,
           CAST(l.type AS INTEGER) AS type_code, l.des1, l.qte,
           substr(l.amjl, 1, 10) AS livraison, substr(e.amjc, 1, 10) AS commande_le,
           e.rs AS fournisseur,
           (SELECT COALESCE(SUM(r.qte), 0) FROM lif_ligne r
             WHERE r.numero = l.numero AND r.ligne = l.ligne
               AND COALESCE(r.corbeille, 0) = 0) AS recu
      FROM cdf_ligne l
      JOIN cdf_entete e ON e.numero = l.numero AND COALESCE(e.corbeille, 0) = 0
     WHERE COALESCE(l.corbeille, 0) = 0
       AND CAST(l.type AS INTEGER) IN (%s)
       AND (COALESCE(l.lpos, 0) = 0
            OR (l.lpos = 1 AND EXISTS (SELECT 1 FROM lif_ligne x
                 WHERE x.numero = l.numero AND x.ligne = l.ligne
                   AND COALESCE(x.corbeille, 0) = 0)))
"""


def _date_ok(v) -> Optional[str]:
    v = (v or "")[:10]
    return v if "2000-01-01" < v < "2090-01-01" else None


def achats_a_venir(conn, conn_erp=None, *, aujourdhui: Optional[str] = None) -> dict:
    """Bobines commandées aux fournisseurs et pas encore reçues.

    { present, lignes: [...], dormantes, non_associees }
    Chaque ligne : n° et ligne de commande, fournisseur, dates, article RVGI,
    laize, reste à recevoir (m, et bobines quand la matière dit son métrage),
    matière MyStock appariée (`erp_article_matiere`, la table des réceptions)
    et sa clé (matière, laize). Triées par date de livraison, retards d'abord.
    """
    from app.services import erp_mirror
    from app.services.reception_rvgi import _appariements

    vide = {"present": False, "lignes": [], "dormantes": 0, "non_associees": 0}
    if conn_erp is None:
        if not erp_mirror.miroir_present():
            return vide
        with erp_mirror.get_erp_db() as c_erp:
            return achats_a_venir(conn, c_erp, aujourdhui=aujourdhui)

    try:
        brut = conn_erp.execute(
            _SQL_ACHATS % ",".join(str(t) for t in TYPES_BOBINE)).fetchall()
    except Exception:  # miroir incomplet : la page reste servie, sans achats
        _log.exception("planning stock matière : commandes fournisseurs illisibles")
        return vide
    try:
        appar = _appariements(conn)
    except Exception:
        appar = {}
    mats = {int(r["id"]): r for r in conn.execute(
        "SELECT id, reference, designation, metres_lineaires_par_bobine AS ml"
        "  FROM matieres_premieres WHERE COALESCE(actif, 1) = 1").fetchall()}

    jour = aujourdhui or date.today().isoformat()
    limite = (date.fromisoformat(jour) - timedelta(days=JOURS_DORMANT)).isoformat()
    lignes, dormantes, non_assoc = [], 0, 0
    for r in brut:
        reste = (_f(r["qte"]) or 0.0) - (_f(r["recu"]) or 0.0)
        if reste <= 0.5:
            continue
        livraison = _date_ok(r["livraison"])
        if livraison and livraison < limite:
            dormantes += 1
            continue
        mid = appar.get((r["code1"], r["code2"], int(r["type_code"])))
        mat = mats.get(mid) if mid else None
        lz = _f(r["code3"])
        ml = _f(mat["ml"]) if mat else None
        if not mat:
            non_assoc += 1
        retard = ((date.fromisoformat(jour) - date.fromisoformat(livraison)).days
                  if livraison and livraison < jour else 0)
        lignes.append({
            "numero": r["numero"], "ligne": r["ligne"],
            "fournisseur": r["fournisseur"],
            "commande_le": _date_ok(r["commande_le"]),
            "livraison": livraison,
            "retard_j": retard,
            "article": f"{r['code1']}/{r['code2']}",
            "designation": r["des1"],
            "laize_mm": lz,
            "qte_ml": round(_f(r["qte"]) or 0.0, 1),
            "recu_ml": round(_f(r["recu"]) or 0.0, 1),
            "reste_ml": round(reste, 1),
            "bobines": round(reste / ml, 1) if ml else None,
            "matiere_id": int(mat["id"]) if mat else None,
            "matiere": (mat["designation"] or mat["reference"]) if mat else None,
            "reference": mat["reference"] if mat else None,
            "cle": cle(mat["id"], lz) if (mat and lz) else None,
        })
    lignes.sort(key=lambda x: (x["livraison"] or "9999", str(x["numero"]), x["ligne"] or 0))
    return {"present": True, "lignes": lignes, "dormantes": dormantes,
            "non_associees": non_assoc}


# ── Besoins totaux du planning ──────────────────────────────────────────

_RANG_ETAT = {MANQUE: 0, JUSTE: 1, OK: 2}


def besoins_totaux(conn, achats: Optional[dict] = None) -> dict:
    """Besoin matière de tout le planning, une ligne par matière et par laize.

    Tous les dossiers en attente et en cours, non déstockés (ceux de
    `projeter`), additionnés par bobine, avec le détail par machine. Les
    machines sont celles des dossiers, jamais une liste écrite ici.

    { machines: [{id, nom}], lignes: [...], non_calculables: [...] }
    Une ligne : matière, laize, besoin total et par machine (clé = id de
    machine en texte), stock en rayon (m et bobines), solde = rayon − besoin
    et son état, à recevoir (commandes RVGI, montrées à part, jamais
    ajoutées au solde), dossiers concernés. Les besoins qu'on ne sait pas
    rattacher à une bobine (matière non associée, métrage incalculable, laize
    inconnue) sont comptés à part, par matière et par raison.
    """
    proj = projeter(conn)
    stocks = proj["stocks"]
    machines: dict = {}
    par_cle: dict = {}
    hors: dict = {}
    for eid in proj["ordre"]:
        d = proj["dossiers"][str(eid)]
        mk = str(d.get("machine_id") or "")
        if mk and mk not in machines:
            machines[mk] = d.get("machine") or ("Machine " + mk)
        for li in d["lignes"]:
            dos = {"id": d["id"], "reference": d["reference"], "client": d["client"],
                   "machine_id": d.get("machine_id"), "machine": d.get("machine"),
                   "planned_start": d["planned_start"], "besoin": li["besoin"]}
            if not li["cle"]:
                h = hors.setdefault((li["etat"], li.get("raison"), li["matiere"] or "—", li["laize_mm"]), {
                    "etat": li["etat"], "raison": li.get("raison"), "matiere": li["matiere"] or "—",
                    "kind": li.get("kind"), "source_value": li.get("source_value"),
                    "matiere_id": li.get("matiere_id"),
                    "libelle": li["libelle"], "laize_mm": li["laize_mm"],
                    "besoin": 0.0, "dossiers": []})
                h["besoin"] += float(li["besoin"] or 0)
                h["dossiers"].append(dos)
                continue
            r = par_cle.get(li["cle"])
            if r is None:
                r = par_cle[li["cle"]] = {
                    "cle": li["cle"], "matiere_id": li["matiere_id"],
                    "matiere": li["matiere"], "reference": li["reference"],
                    "libelle": li["libelle"], "laize_mm": li["laize_mm"],
                    "ml_bobine": li["ml_bobine"], "besoin": 0.0,
                    "par_machine": {}, "dossiers": []}
            b = float(li["besoin"] or 0)
            r["besoin"] += b
            if mk:
                r["par_machine"][mk] = r["par_machine"].get(mk, 0.0) + b
            r["dossiers"].append(dos)

    if achats is None:
        achats = achats_a_venir(conn)
    achats_cle: dict = {}
    for a in achats.get("lignes") or []:
        if a["cle"]:
            achats_cle.setdefault(a["cle"], []).append(a)

    cats = {int(x["id"]): (x["categorie"] or "") for x in conn.execute(
        "SELECT id, categorie FROM matieres_premieres")}
    lignes = []
    for k, r in par_cle.items():
        st = stocks.get(k) or {}
        rayon = st.get("stock_ml") if st else 0.0
        r["besoin"] = round(r["besoin"], 1)
        r["par_machine"] = {m: round(v, 1) for m, v in r["par_machine"].items()}
        r["stock_ml"] = None if rayon is None else round(rayon, 1)
        r["bobines"] = st.get("bobines", 0.0) if st else 0.0
        r["ml_bobine"] = r["ml_bobine"] or st.get("ml_bobine")
        r["categorie"] = cats.get(int(r["matiere_id"])) if r["matiere_id"] else ""
        if rayon is None:
            r["solde_ml"], r["etat"] = None, INCONNU
        else:
            solde = rayon - r["besoin"]
            r["solde_ml"], r["etat"] = round(solde, 1), _etat(solde, r["ml_bobine"])
        ach = achats_cle.get(k) or []
        r["a_recevoir_ml"] = round(sum(a["reste_ml"] for a in ach), 1)
        r["achats"] = [{x: a[x] for x in ("numero", "ligne", "fournisseur", "livraison",
                                          "retard_j", "reste_ml", "bobines")} for a in ach]
        lignes.append(r)
    lignes.sort(key=lambda r: (_RANG_ETAT.get(r["etat"], 3),
                               _sans_accents(r["matiere"]), r["laize_mm"] or 0))
    non_calc = sorted(hors.values(), key=lambda h: (h["etat"], _sans_accents(h["matiere"])))
    for h in non_calc:
        h["besoin"] = round(h["besoin"], 1)
    return {"machines": [{"id": int(m) if m.isdigit() else m, "nom": n}
                         for m, n in sorted(machines.items(), key=lambda x: _sans_accents(x[1]))],
            "lignes": lignes, "non_calculables": non_calc}


# ── Recherche d'une matière ─────────────────────────────────────────────


def _prix_m2(conn, declinaison_id: int, reglages) -> Optional[float]:
    """Coût rendu au m² d'une déclinaison, celui de la fiche Coûts matières."""
    from app.services.pricing import compute_material_price_per_m2
    from app.services.pricing.repository import declinaison_to_pricing_material
    try:
        param = mystock_prix.parametrage(conn, declinaison_id)
        if not param:
            return None
        res = compute_material_price_per_m2(declinaison_to_pricing_material(param), reglages)
        v = float(res.price_eur_per_m2)
        return round(v, 4) if v > 0 else None
    except Exception:  # prix non paramétré : la ligne s'affiche sans prix
        return None


def categories_laizees(conn) -> list:
    """Catégories de matières en bobine réellement présentes dans MyStock,
    pour les pastilles de la recherche : [{code, libelle}]."""
    vues = {str(m.get("categorie") or "").strip().lower()
            for m in mystock_prix.list_materials(conn)
            if mystock_prix.is_laizee(m.get("categorie"))}
    return [{"code": c, "libelle": c.capitalize()} for c in sorted(vues) if c]


def _distance_1(a: str, b: str) -> bool:
    """Vrai si `a` et `b` diffèrent d'au plus une lettre (ajout, retrait,
    remplacement ou inversion de deux voisines) : la faute de frappe courante."""
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        diff = [k for k in range(la) if a[k] != b[k]]
        if len(diff) == 1:
            return True
        return (len(diff) == 2 and diff[1] == diff[0] + 1
                and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]])
    if la > lb:
        a, b = b, a
    k = 0
    while k < len(a) and a[k] == b[k]:
        k += 1
    return a[k:] == b[k + 1:]


# Mots qui ne disent rien de la matière cherchée.
_MOTS_VIDES = frozenset({"mm", "laize", "de", "du", "en", "la", "le", "les", "et", "a"})
_RE_LAIZE = re.compile(r"^(\d{2,4}(?:[.,]\d)?)(?:mm)?$")
# Laize absente : on propose les laizes au-dessus jusqu'à cet écart (à refendre).
LAIZE_PROCHE_MM = float(os.getenv("PLANNING_LAIZE_PROCHE_MM", "60"))


def _analyser(q: str) -> list:
    """Découpe la recherche en mots utiles : « 333mm », « 333 mm » et
    « laize 333 » donnent tous la laize 333."""
    mots = []
    for w in _sans_accents(q).replace("/", " ").split():
        w = w.strip(".,;:")
        if not w or w in _MOTS_VIDES:
            continue
        m = _RE_LAIZE.match(w)
        mots.append({"mot": w, "nombre": float(m.group(1).replace(",", ".")) if m else None})
    return mots


def rechercher(conn, q: str, *, avec_prix: bool = True, limite: int = 12,
               achats: Optional[dict] = None, categorie: Optional[str] = None) -> list:
    """Matières laizées qui répondent à `q`, laize par laize.

    Recherche « intelligente » (retour du 07/12/2026) :
    - sans accents ni casse, tous les mots doivent se retrouver ;
    - un nombre est d'abord une LAIZE : « thermique 333 » rend les matières
      thermiques qui ont du 333, et seulement cette laize. À défaut de 333
      exact, les laizes juste au-dessus (jusqu'à LAIZE_PROCHE_MM) sont
      proposées, marquées `proche`. Sinon le nombre se cherche dans le texte
      comme un mot entier (« vélin 80 ») ;
    - une faute de frappe d'une lettre passe sur les mots de 5 lettres et plus ;
    - `categorie` (frontal, glassine, complexe) restreint la liste ; seule,
      sans texte, elle liste toute la catégorie ;
    - classement : mots trouvés tels quels d'abord, puis stock libre.

    Par laize : stock en rayon, réservé par les dossiers du planning, stock
    libre, emplacements, achats à venir et prix rendu au m².
    `achats` : le résultat de `achats_a_venir`, lu dans le miroir s'il manque.
    """
    mots = _analyser(q)
    cat = (categorie or "").strip().lower() or None
    if not mots and not cat:
        return []
    mats = [m for m in mystock_prix.list_materials(conn)
            if mystock_prix.is_laizee(m.get("categorie"))
            and (cat is None or str(m.get("categorie") or "").strip().lower() == cat)]

    def _texte(m):
        return " ".join(_sans_accents(x) for x in (
            m.get("reference"), m.get("designation"), m.get("sous_section"),
            m.get("sous_categorie"), m.get("categorie"), *(m.get("libelles_techniques") or [])))

    proj = projeter(conn)
    reserve: dict = {}
    for d in proj["dossiers"].values():
        for li in d["lignes"]:
            if li["cle"] and li["besoin"]:
                r = reserve.setdefault(li["cle"], {"besoin": 0.0, "dossiers": []})
                r["besoin"] += float(li["besoin"])
                r["dossiers"].append({
                    "id": d["id"], "reference": d["reference"], "client": d["client"],
                    "machine_id": d.get("machine_id"),
                    "machine": d["machine"], "planned_start": d["planned_start"],
                    "besoin": li["besoin"], "apres": li["apres"], "etat": li.get("etat"),
                })
    if achats is None:
        achats = achats_a_venir(conn)
    par_cle_achat: dict = {}
    for a in achats.get("lignes") or []:
        if a["cle"]:
            par_cle_achat.setdefault(a["cle"], []).append(a)

    stocks_par_mat: dict = {}
    for st in proj["stocks"].values():
        if (st.get("bobines") or 0) > 0:
            stocks_par_mat.setdefault(int(st["matiere_id"]), set()).add(round(st["laize_mm"], 1))

    def _laizes(m) -> set:
        mid = int(m["id"])
        lz = {round(d["laize_mm"], 1) for d in (m.get("declinaisons") or []) if d.get("laize_mm")}
        lz |= stocks_par_mat.get(mid, set())
        lz |= {float(k.split("|")[1]) for k in reserve if int(k.split("|")[0]) == mid}
        lz |= {float(k.split("|")[1]) for k in par_cle_achat if int(k.split("|")[0]) == mid}
        return lz

    def _correspond(m):
        """None si la matière ne répond pas ; sinon (score, laizes retenues ou
        None pour toutes, laizes proches)."""
        texte = _texte(m)
        mots_texte = texte.split()
        laizes = _laizes(m)
        score, retenues, proches = 0, None, set()
        for w in mots:
            n = w["nombre"]
            if n is not None:
                if n in laizes:
                    retenues = (retenues or set()) | {n}
                    score += 3
                    continue
                if re.search(r"(?<![0-9])" + re.escape(w["mot"]) + r"(?![0-9])", texte):
                    score += 2
                    continue
                au_dessus = {lz for lz in laizes if n < lz <= n + LAIZE_PROCHE_MM}
                if au_dessus:
                    proches |= au_dessus
                    retenues = (retenues or set()) | au_dessus
                    score += 1
                    continue
                return None
            if w["mot"] in texte:
                score += 2 if w["mot"] in mots_texte else 1
                continue
            if len(w["mot"]) >= 5 and any(_distance_1(w["mot"], t) for t in mots_texte):
                continue
            return None
        return score, retenues, proches

    candidats = []
    for m in mats:
        c = _correspond(m) if mots else (0, None, set())
        if c is not None:
            candidats.append((m, c))
    if not candidats:
        return []

    def _libre_total(m, retenues):
        mid, tot = int(m["id"]), 0.0
        for k, st in proj["stocks"].items():
            if st["matiere_id"] != mid or st.get("stock_ml") is None:
                continue
            if retenues is not None and round(st["laize_mm"], 1) not in retenues:
                continue
            tot += float(st["stock_ml"]) - (reserve.get(k) or {"besoin": 0.0})["besoin"]
        return tot

    candidats.sort(key=lambda x: (-x[1][0], -_libre_total(x[0], x[1][1]),
                                  _sans_accents(x[0].get("designation") or x[0].get("reference"))))
    plafond = limite if any(w["nombre"] is None for w in mots) or not mots else max(limite, 30)
    candidats = candidats[:plafond]

    reglages = None
    if avec_prix:
        try:
            from app.services.pricing.repository import load_pricing_settings
            reglages = load_pricing_settings(conn)
        except Exception:
            _log.exception("planning stock matière : réglages de prix illisibles")
            avec_prix = False

    out = []
    for m, (_score, retenues, proches) in candidats:
        mid = int(m["id"])
        decl_par_laize = {round(d["laize_mm"], 1): d for d in (m.get("declinaisons") or [])
                          if d.get("laize_mm")}
        laizes = _laizes(m)
        if retenues is not None:
            laizes &= retenues
        lignes = []
        for lz in sorted(laizes):
            k = cle(mid, lz)
            st = proj["stocks"].get(k) or {}
            res = reserve.get(k) or {"besoin": 0.0, "dossiers": []}
            stock_ml = st.get("stock_ml") if st else 0.0
            dec = decl_par_laize.get(lz)
            fourn = None
            if dec:
                p = next((x for x in dec.get("lignes") or [] if x.get("principal")), None)
                fourn = (p or {}).get("fournisseur_nom")
            cdes = par_cle_achat.get(k) or []
            lignes.append({
                "laize_mm": lz,
                "bobines": st.get("bobines", 0.0) if st else 0.0,
                "ml_bobine": st.get("ml_bobine") if st else None,
                "stock_ml": stock_ml,
                "reserve_ml": round(res["besoin"], 1),
                "libre_ml": (round(stock_ml - res["besoin"], 1)
                             if stock_ml is not None else None),
                "dossiers": res["dossiers"],
                "emplacements": st.get("emplacements", []) if st else [],
                "a_recevoir_ml": round(sum(a["reste_ml"] for a in cdes), 1),
                "achats": [{x: a[x] for x in ("numero", "ligne", "fournisseur", "livraison",
                                               "retard_j", "reste_ml", "bobines")}
                           for a in cdes],
                "prix_m2": (_prix_m2(conn, dec["id"], reglages)
                            if (avec_prix and dec) else None),
                "fournisseur": fourn if avec_prix else None,
                "proche": lz in proches,
            })
        out.append({
            "matiere_id": mid,
            "reference": m.get("reference"),
            "designation": m.get("designation"),
            "categorie": m.get("categorie"),
            "prix_maj_le": m.get("prix_maj_le") if avec_prix else None,
            "laizes": lignes,
        })
    return out
