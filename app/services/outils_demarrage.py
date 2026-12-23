"""Outil confirmé au démarrage du dossier : quelle plaque tourne vraiment.

La fiche technique dit quelle plaque le dossier DEVAIT utiliser. Au démarrage,
le conducteur confirme d'un appui ou change ; ce qu'il choisit est gardé dans
`outils_demarrage` avec l'écart à la fiche. C'est ce qui rend calculable le
métrage d'une plaque sans que personne ne le recopie à la main.

Quelles natures se confirment au démarrage : `outil_types.au_demarrage`,
attribut du référentiel — jamais une liste écrite ici. Quelle colonne de la
fiche porte l'outil d'une nature : la nature dont la source est la table
des outils de découpe (`source_table = 'out_dec'`) se lit sur la fiche, comme
dans la recherche (`outils._chercher_fiches`) ; celle dont la source est la
table des matières (`mat_mat`, le cliché) se lit sur la fiche de fabrication
RVGI de l'article (`gpr_ff.cliche`). Les autres natures se confirment sans
proposition de la fiche : l'outil en place sur la machine est proposé.

D'où vient l'outil proposé (demande du 13/12/2026), dans l'ordre :
1. l'OF relié au dossier, quand sa case outil est remplie (OF créé ou corrigé
   dans MySifa : la correction de l'ADV passe avant la fiche) ;
2. la fiche technique ;
3. la dernière production du même produit (outil confirmé ou posé), de
   préférence sur la même machine — une indication, pas une prescription :
   aucun écart n'est mesuré contre elle ;
4. l'outil en place sur la machine (côté poste).
Les deux premières PRESCRIVENT : `numero_prevu` et `conforme` en mesurent
l'écart.

Une nature `sans_outil_admis` (le cliché) accepte la réponse « aucun » :
gardée dans `outils_demarrage.sans_outil`, elle dit qu'aucun outil de la
nature ne tourne sur ce dossier — ce n'est pas un oubli.

Rien ici ne bloque une saisie : le démarrage d'un dossier est enregistré même
si l'outil ne l'est pas. Le refuser ferait saisir un numéro faux pour passer.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from config import FORMES_OUTIL_DECOUPE
from app.services import outils as ref

TABLE = "outils_demarrage"
_RANG_MAX = 3


def _sans_accent(txt: Any) -> str:
    out = str(txt or "").strip().lower()
    for a, b in (("é", "e"), ("è", "e"), ("ê", "e"), ("à", "a"), ("ç", "c")):
        out = out.replace(a, b)
    return out


def est_forme_decoupe(forme: Any) -> bool:
    f = _sans_accent(forme)
    return bool(f) and any(f.startswith(_sans_accent(p)) for p in FORMES_OUTIL_DECOUPE)


def table_existe(conn) -> bool:
    return bool(conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)
    ).fetchone())


def types_au_demarrage(conn) -> List[Dict[str, Any]]:
    return [t for t in ref.list_types(conn) if t.get("au_demarrage")]


# ── Ce que la fiche prévoit ──────────────────────────────────────────────

def _entree_planning(conn, no_dossier: str, machine_id: Optional[int]):
    """Le créneau du dossier : il porte la clé produit et la laize qui
    départagent les fiches d'un même produit."""
    params: List[Any] = [no_dossier, no_dossier]
    tri_machine = ""
    if machine_id:
        tri_machine = "CASE WHEN machine_id = ? THEN 0 ELSE 1 END, "
        params.append(machine_id)
    return conn.execute(
        f"""SELECT id, reference, ref_produit, laize, of_import_id
            FROM planning_entries
            WHERE trim(reference) = trim(?) OR trim(COALESCE(numero_of,'')) = trim(?)
            ORDER BY {tri_machine}CASE WHEN statut = 'termine' THEN 1 ELSE 0 END, id DESC
            LIMIT 1""",
        params,
    ).fetchone()


def fiche_du_dossier(conn, no_dossier: str, machine_nom: str = "",
                     machine_id: Optional[int] = None) -> Optional[Dict[str, Any]]:
    from app.services.fiche_choix import choisir_fiche

    if not (no_dossier or "").strip():
        return None
    try:
        pe = _entree_planning(conn, no_dossier, machine_id)
        ref_produit = (pe["ref_produit"] if pe else None) or no_dossier
        laize = pe["laize"] if pe else None
        return choisir_fiche(conn, ref_produit, machine=machine_nom or None, laize=laize,
                             dossier_id=(pe["id"] if pe else None))
    except sqlite3.Error:
        return None


def _article_de_la_fiche(fiche: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    """Le couple code1/code2 de l'article que décrit la fiche."""
    try:
        from app.services.fiche_ref_parser import normalize_ref_produit
    except Exception:
        return None
    for source in (fiche.get("ref_produit_norm"), fiche.get("reference")):
        norm = normalize_ref_produit(str(source)) if source else None
        if norm and "/" in norm:
            a, b = norm.split("/", 1)
            return a.strip(), b.strip()
    return None


def _cliche_rvgi(fiche: Dict[str, Any]) -> Optional[str]:
    """Le cliché que la fiche de fabrication RVGI de l'article prévoit
    (`gpr_ff.cliche`, « 601/0162 »). Ne lève jamais : sans miroir, ou sans
    cliché sur la fiche, rien n'est proposé."""
    article = _article_de_la_fiche(fiche)
    if not article:
        return None
    try:
        from app.services import erp_mirror as miroir
        if not miroir.miroir_present():
            return None
        with miroir.get_erp_db() as c:
            if "gpr_ff" not in miroir.tables_presentes(c):
                return None
            r = c.execute(
                "SELECT cliche FROM gpr_ff WHERE corbeille = 0 AND code1 = ? AND code2 = ? "
                "ORDER BY COALESCE(amj,'') DESC LIMIT 1", article,
            ).fetchone()
    except Exception:
        return None
    numero = str((r[0] if r else None) or "").strip()
    return numero or None


def outils_prevus(fiche: Optional[Dict[str, Any]], type_info: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Les outils de la nature que la fiche prévoit, dans l'ordre de la fiche."""
    source = (type_info.get("source_table") or "") if fiche else ""
    if source == "mat_mat":
        numero = _cliche_rvgi(fiche)
        return [{"rang": 1, "numero": numero, "forme": None}] if numero else []
    if source != "out_dec":
        return []
    prevus = []
    for i in range(1, _RANG_MAX + 1):
        numero = str(fiche.get(f"outil{i}_numero_sifa") or "").strip()
        if not numero or numero == "0":
            continue
        if not est_forme_decoupe(fiche.get(f"outil{i}_forme")):
            continue
        prevus.append({"rang": len(prevus) + 1, "numero": numero,
                       "forme": (fiche.get(f"outil{i}_forme") or "").strip() or None})
    return prevus


SOURCE_OF, SOURCE_FICHE, SOURCE_HISTORIQUE = "of", "fiche", "historique"


def _of_du_dossier(conn, no_dossier: str, machine_id: Optional[int]) -> Optional[Dict[str, Any]]:
    """L'OF relié au créneau du dossier (`planning_entries.of_import_id`)."""
    try:
        pe = _entree_planning(conn, no_dossier, machine_id)
        if not pe or not pe["of_import_id"]:
            return None
        r = conn.execute("SELECT * FROM of_imports WHERE id = ?", (pe["of_import_id"],)).fetchone()
        return dict(r) if r else None
    except sqlite3.Error:
        return None


def outils_de_l_of(of: Optional[Dict[str, Any]], type_info: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Les outils de découpe que l'OF porte (cases outil 1 et 2). Seule la
    nature lue sur la table des outils de découpe a ses cases sur l'OF."""
    if not of or (type_info.get("source_table") or "") != "out_dec":
        return []
    prevus = []
    for i in (1, 2):
        numero = str(of.get(f"outil_{i}_numero") or "").strip()
        if not numero or numero == "0":
            continue
        forme = (of.get(f"outil_{i}_forme") or "").strip() or None
        if forme and not est_forme_decoupe(forme):
            continue
        prevus.append({"rang": len(prevus) + 1, "numero": numero, "forme": forme})
    return prevus


def prescrits(conn, *, no_dossier: str, machine_nom: str, machine_id: Optional[int],
              fiche: Optional[Dict[str, Any]], type_info: Dict[str, Any]
              ) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """Ce que le dossier PRESCRIT pour la nature : l'OF s'il en porte, sinon
    la fiche. Rend (outils, source)."""
    de_l_of = outils_de_l_of(_of_du_dossier(conn, no_dossier, machine_id), type_info) if no_dossier else []
    if de_l_of:
        return de_l_of, SOURCE_OF
    de_la_fiche = outils_prevus(fiche, type_info)
    return de_la_fiche, (SOURCE_FICHE if de_la_fiche else None)


def derniere_production(conn, *, no_dossier: str, machine_nom: str, machine_id: Optional[int],
                        type_cle: str) -> Optional[Dict[str, Any]]:
    """L'outil de la nature au dernier passage du même produit : confirmé au
    démarrage (rang 1) ou posé par un changement, sur un dossier de même clé
    produit. La même machine d'abord (sa fiche peut prévoir un autre outil),
    puis la plus récente. None si le produit n'est jamais passé ici."""
    try:
        pe = _entree_planning(conn, no_dossier, machine_id)
        produit = (pe["ref_produit"] or "").strip() if pe else ""
        if not produit:
            return None
        dossiers = "(SELECT trim(reference) FROM planning_entries WHERE trim(ref_produit) = trim(?))"
        codes = [c for c, t in ref.codes_par_type(conn).items() if t == type_cle]
        requetes, params = [], []
        if codes:
            requetes.append(
                f"""SELECT pd.outil_apres_id AS oid, pd.date_operation AS dt, pd.id AS sid,
                           pd.no_dossier AS dossier, pd.machine AS machine
                    FROM production_data pd
                    WHERE pd.operation_code IN ({",".join("?" for _ in codes)})
                      AND pd.outil_apres_id IS NOT NULL AND COALESCE(pd.est_annule, 0) = 0
                      AND trim(pd.no_dossier) IN {dossiers}""")
            params.extend([*codes, produit])
        if table_existe(conn):
            requetes.append(
                f"""SELECT od.outil_id AS oid, pd.date_operation AS dt, pd.id AS sid,
                           pd.no_dossier AS dossier, pd.machine AS machine
                    FROM {TABLE} od JOIN production_data pd ON pd.id = od.saisie_id
                    WHERE od.type_cle = ? AND od.rang = 1 AND od.outil_id IS NOT NULL
                      AND COALESCE(pd.est_annule, 0) = 0
                      AND trim(pd.no_dossier) IN {dossiers}""")
            params.extend([type_cle, produit])
        if not requetes:
            return None
        row = conn.execute(
            "SELECT * FROM (" + " UNION ALL ".join(requetes) + ") "
            "ORDER BY CASE WHEN trim(machine) = trim(?) THEN 0 ELSE 1 END, dt DESC, sid DESC LIMIT 1",
            [*params, machine_nom or ""],
        ).fetchone()
    except sqlite3.Error:
        return None
    if not row:
        return None
    outil = ref.get_outil(conn, row["oid"])
    if not outil or outil.get("type_cle") != type_cle:
        return None
    return {"outil": outil, "date": row["dt"], "dossier": row["dossier"], "machine": row["machine"]}


def _marquer_hs(conn, natures: List[Dict[str, Any]]) -> None:
    """Pose `hs` sur chaque outil proposé : remonter un outil signalé HS doit
    se voir avant de démarrer. Jamais bloquant."""
    from app.services import outils_parc
    try:
        for n in natures:
            proposes = [n["en_place"], (n["derniere_production"] or {}).get("outil")]
            proposes += [ligne["prevu"] for ligne in n["lignes"]]
            for o in proposes:
                if o and o.get("id"):
                    o["hs"] = outils_parc.hs_en_cours(conn, o["id"])
    except sqlite3.Error:
        pass


def contexte(conn, *, no_dossier: str, machine: Dict[str, Any]) -> Dict[str, Any]:
    """Ce que l'écran « Démarrer un dossier » propose, nature par nature."""
    natures = types_au_demarrage(conn)
    if not natures or not table_existe(conn):
        return {"natures": [], "fiche": None}
    fiche = fiche_du_dossier(conn, no_dossier, machine.get("nom") or "", machine.get("id"))
    sortie = []
    for t in natures:
        en_place = ref.dernier_outil_monte(
            conn, machine_nom=machine.get("nom") or "",
            machine_code=machine.get("code") or "", type_cle=t["cle"],
        )
        lignes = []
        prevus, source = prescrits(conn, no_dossier=no_dossier, machine_nom=machine.get("nom") or "",
                                   machine_id=machine.get("id"), fiche=fiche, type_info=t)
        for p in prevus:
            local = ref.trouver_par_numero(conn, t["cle"], p["numero"])
            lignes.append({
                "rang": p["rang"],
                "prevu": {
                    "id": local["id"] if local else None,
                    "numero": local["numero"] if local else p["numero"],
                    "label": (local["label"] if local else None) or p["forme"],
                    # Numéro venu d'un document (OF, fiche) : pas « à valider ».
                    "origine": ref.ORIGINE_REFERENTIEL if local else ref.ORIGINE_FICHE,
                },
            })
        derniere = None
        if not lignes:
            derniere = derniere_production(conn, no_dossier=no_dossier,
                                           machine_nom=machine.get("nom") or "",
                                           machine_id=machine.get("id"), type_cle=t["cle"])
            # Rien de prescrit : une ligne quand même. Le poste propose l'outil
            # du dernier passage du produit, sinon celui en place.
            lignes.append({"rang": 1, "prevu": None})
        sortie.append({
            "type_cle": t["cle"],
            "label": t["label"],
            "sans_outil_admis": bool(t.get("sans_outil_admis")),
            "en_place": en_place,
            "source": source,
            "derniere_production": ({
                "outil": derniere["outil"], "date": derniere["date"],
                "dossier": derniere["dossier"], "machine": derniere["machine"],
            } if derniere else None),
            "lignes": lignes,
        })
    _marquer_hs(conn, sortie)
    return {
        "natures": sortie,
        "fiche": {"id": fiche["id"], "reference": fiche.get("reference")} if fiche else None,
    }


# ── Enregistrement ───────────────────────────────────────────────────────

def _entier(v) -> Optional[int]:
    try:
        return int(v) if v not in (None, "", "null") else None
    except (TypeError, ValueError):
        return None


def enregistrer(conn, *, saisie_id: int, choix: Any, machine: str, no_dossier: Optional[str],
                date_operation: str, cree_par: str,
                machine_id: Optional[int] = None) -> List[Dict[str, Any]]:
    """Écrit les outils confirmés au démarrage. `choix` vient du poste :
    [{type, rang, outil_id} | {type, rang, numero, label, origine}
     | {type, rang, aucun: true}] — `aucun` seulement pour une nature
    `sans_outil_admis`.

    L'outil prévu est relu ici sur la fiche, pas pris dans la requête : c'est
    l'écart à la fiche qu'on mesure, il ne se déclare pas. Rend les lignes
    écrites ; une entrée invalide est ignorée, jamais bloquante."""
    if not isinstance(choix, list) or not choix or not table_existe(conn):
        return []
    natures = {t["cle"]: t for t in types_au_demarrage(conn)}
    fiche = fiche_du_dossier(conn, no_dossier or "", machine, machine_id) if no_dossier else None
    maintenant = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    ecrites: List[Dict[str, Any]] = []
    vus = set()
    for c in choix[:10]:
        if not isinstance(c, dict):
            continue
        type_cle = str(c.get("type") or c.get("type_cle") or "").strip()
        rang = _entier(c.get("rang")) or 1
        if type_cle not in natures or not (1 <= rang <= _RANG_MAX) or (type_cle, rang) in vus:
            continue
        outil = None
        aucun = bool(c.get("aucun")) and bool(natures[type_cle].get("sans_outil_admis"))
        oid = None if aucun else _entier(c.get("outil_id"))
        try:
            if aucun:
                pass
            elif oid is not None:
                outil = ref.get_outil(conn, oid)
                if outil and outil["type_cle"] != type_cle:
                    outil = None
            elif c.get("numero"):
                outil = ref.resoudre(
                    conn, type_cle=type_cle, numero=c.get("numero"), label=c.get("label"),
                    origine=str(c.get("origine") or "").strip(), cree_par=cree_par,
                )
        except ValueError:
            outil = None
        if not outil and not aucun:
            continue
        prevus, source_prevu = prescrits(conn, no_dossier=no_dossier or "", machine_nom=machine,
                                         machine_id=machine_id, fiche=fiche,
                                         type_info=natures[type_cle])
        prevu = next((p for p in prevus if p["rang"] == rang), None)
        prevu_local = ref.trouver_par_numero(conn, type_cle, prevu["numero"]) if prevu else None
        conforme = None
        if prevu:
            conforme = 1 if outil and outil["numero"].lower() == prevu["numero"].lower() else 0
        conn.execute(
            f"""INSERT OR REPLACE INTO {TABLE}
                (saisie_id, type_cle, rang, outil_id, sans_outil, outil_prevu_id, numero_prevu,
                 conforme, machine, no_dossier, date_operation, cree_par, created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (saisie_id, type_cle, rang, outil["id"] if outil else None, 1 if aucun else 0,
             prevu_local["id"] if prevu_local else None,
             prevu["numero"] if prevu else None,
             conforme, machine, no_dossier, date_operation, cree_par, maintenant),
        )
        vus.add((type_cle, rang))
        ecrites.append({"type_cle": type_cle, "label": natures[type_cle]["label"],
                        "rang": rang, "numero": outil["numero"] if outil else None,
                        "aucun": aucun,
                        "numero_prevu": prevu["numero"] if prevu else None,
                        "source_prevu": source_prevu if prevu else None,
                        "conforme": conforme})
    return ecrites


def trace(conn, ecrites: List[Dict[str, Any]]) -> str:
    """La phrase lisible ajoutée au commentaire de la saisie : c'est la colonne
    que lisent le retour de prod, les points de production et les exports."""
    morceaux = []
    for e in ecrites:
        txt = (f"Pas de {e['label'].lower()}" if e.get("aucun")
               else f"{e['label']} {e['numero']}")
        if e["conforme"] == 0:
            txt += f" ({'OF' if e.get('source_prevu') == SOURCE_OF else 'fiche'} : {e['numero_prevu']})"
        morceaux.append(txt)
    return " · ".join(morceaux)
