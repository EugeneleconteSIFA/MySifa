"""Le parc d'outils de l'atelier, nature par nature — MyProd › Outils.

Le référentiel local `outils` ne contient que ce qui a déjà été monté, saisi à
la main ou seedé depuis les fiches techniques. Les listes complètes existent
dans RVGI depuis toujours (`outil_types.source_table` dit où). L'écran les
fusionne par numéro, comme la recherche du conducteur (`outils.rechercher`) :

- une ligne RVGI apporte ce que l'ERP sait de l'outil (format, poses, dents,
  désignation…) ;
- une ligne locale apporte son état MySifa (actif, à valider) et son usage
  réel, lu dans les saisies : changements d'outil et confirmations au
  démarrage d'un dossier.

Lecture seule. Le référentiel s'édite dans Paramètres, RVGI ne s'écrit jamais.
"""

from __future__ import annotations

import sqlite3
from typing import Any, Dict, List, Optional

from app.services import outils as ref

# Plafond de lignes lues dans le miroir pour une nature. Le plus gros parc
# (outils de découpe) compte moins de 3 000 lignes vivantes.
_RVGI_MAX = 6000

# Comment lire chaque table source du miroir comme un parc d'outils.
# Connaissance du schéma RVGI, au même titre que `outils._LECTEURS_RVGI` :
# QUELLE table sert à quelle nature reste en base.
#   colonnes : (clé, libellé, famille d'affichage) — servies au front, qui
#              n'en déclare aucune lui-même.
_PARCS_RVGI: Dict[str, Dict[str, Any]] = {
    "out_dec": {
        "select": "CAST(numero AS TEXT) AS numero, code, ftl, fta, nbl, nba, nbt, "
                  "nbd, numclt, rclt, amj",
        "colonnes": [
            ("code", "Code", "texte"),
            ("format", "Format (mm)", "texte"),
            ("poses", "Poses", "texte"),
            ("dents", "Dents", "nombre"),
            ("client", "Client", "texte"),
            ("cree_le", "Créé le", "date"),
        ],
    },
    "out_cyl": {
        "select": "COALESCE(NULLIF(TRIM(code),''), CAST(nbd AS TEXT)) AS numero, "
                  "code, nbd, dmax, qte, com",
        "colonnes": [
            ("dents", "Dents", "nombre"),
            ("developpe", "Développé (mm)", "nombre"),
            ("exemplaires", "Exemplaires", "nombre"),
            ("commentaire", "Commentaire", "texte"),
        ],
    },
    "mat_mat": {
        "select": "TRIM(COALESCE(code1,'')) || '/' || TRIM(COALESCE(code2,'')) AS numero, "
                  "libc1, ref, numfou",
        "colonnes": [
            ("designation", "Désignation", "texte"),
            ("article", "Article client", "texte"),
            ("fournisseur", "Fournisseur", "texte"),
        ],
    },
}


def _date_ou_rien(v: Any) -> Optional[str]:
    """RVGI écrit `1999-11-30` pour une date vide."""
    s = str(v or "").strip()[:10]
    if not s or s.startswith("1999-11-30") or s.startswith("0000"):
        return None
    return s


def _nombre(v: Any) -> Optional[float]:
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    return n if n else None


def _entier(v: Any) -> Optional[int]:
    n = _nombre(v)
    return int(n) if n is not None else None


def _texte(v: Any) -> Optional[str]:
    s = str(v or "").strip()
    return s or None


def _ligne_rvgi(table: str, r: sqlite3.Row) -> Dict[str, Any]:
    if table == "out_dec":
        ftl, fta = _nombre(r["ftl"]), _nombre(r["fta"])
        nbl, nba, nbt = _entier(r["nbl"]), _entier(r["nba"]), _entier(r["nbt"])
        client = None
        numclt = _entier(r["numclt"])
        if numclt:
            rclt = _texte(r["rclt"])
            client = f"{numclt}/{rclt}" if rclt else str(numclt)
        fmt = lambda n: ("%g" % n).replace(".", ",")
        return {
            "code": _texte(r["code"]),
            "format": f"{fmt(ftl)} × {fmt(fta)}" if ftl and fta else None,
            "poses": (f"{nbl} × {nba} = {nbt}" if nbl and nba and nbt
                      else (str(nbt) if nbt else None)),
            "dents": _entier(r["nbd"]),
            "client": client,
            "cree_le": _date_ou_rien(r["amj"]),
        }
    if table == "out_cyl":
        return {
            "dents": _entier(r["nbd"]),
            "developpe": _nombre(r["dmax"]),
            "exemplaires": _entier(r["qte"]) or 0,
            "commentaire": _texte(r["com"]),
        }
    if table == "mat_mat":
        numfou = _entier(r["numfou"])
        return {
            "designation": _texte(r["libc1"]),
            "article": _texte(r["ref"]),
            "fournisseur": str(numfou) if numfou else None,
        }
    return {}


def _fusionner_rvgi(table: str, a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    """Deux lignes RVGI pour un même numéro. Les cylindres en sont pleins : un
    magnétique de 105 dents a une ligne par machine. On cumule les exemplaires
    et on garde le premier renseignement non vide pour le reste."""
    out = dict(a)
    for k, v in b.items():
        if k == "exemplaires":
            out[k] = (a.get(k) or 0) + (v or 0)
        elif out.get(k) in (None, "") and v not in (None, ""):
            out[k] = v
    return out


def _lire_rvgi(type_info: Dict[str, Any]) -> Dict[str, Any]:
    """Rend {"disponible", "colonnes", "lignes": {numero_minuscule: (numero, infos)}}.
    Ne lève jamais : sans miroir, l'écran garde le référentiel local."""
    table = (type_info.get("source_table") or "").strip()
    lecteur = _PARCS_RVGI.get(table)
    vide = {"disponible": False, "table": table or None, "colonnes": [], "lignes": {}}
    if not lecteur:
        return vide
    colonnes = [{"cle": c, "label": l, "famille": f} for c, l, f in lecteur["colonnes"]]
    try:
        from app.services import erp_mirror as miroir
    except Exception:
        return vide
    if not miroir.miroir_present():
        return {**vide, "colonnes": colonnes}
    where = ["corbeille = 0"]
    params: List[Any] = []
    types = ref._types_autorises(type_info.get("source_types"))
    if types:
        where.append("type IN (" + ",".join("?" for _ in types) + ")")
        params.extend(types)
    params.append(_RVGI_MAX)
    sql = f"SELECT {lecteur['select']} FROM {table} WHERE {' AND '.join(where)} LIMIT ?"
    lignes: Dict[str, Any] = {}
    try:
        with miroir.get_erp_db() as conn_erp:
            if table not in miroir.tables_presentes(conn_erp):
                return {**vide, "colonnes": colonnes}
            for r in conn_erp.execute(sql, params).fetchall():
                numero = str(r["numero"] or "").strip()
                if not numero or numero in ("/", "0"):
                    continue
                infos = _ligne_rvgi(table, r)
                cle = numero.lower()
                if cle in lignes:
                    lignes[cle] = (lignes[cle][0], _fusionner_rvgi(table, lignes[cle][1], infos))
                else:
                    lignes[cle] = (numero, infos)
    except Exception:
        return {**vide, "colonnes": colonnes}
    return {"disponible": True, "table": table, "colonnes": colonnes, "lignes": lignes}


# ── Usage réel, d'après les saisies ──────────────────────────────────────
# Un événement est rattaché à la nature de l'OUTIL (jointure sur `outils`),
# pas à celle du code opération : un outil rangé après coup dans une autre
# nature (un sheeter saisi comme plaque) emporte ses poses avec lui.

def _evenements_sql(conn, type_cle: Optional[str] = None, outil_id: Optional[int] = None):
    """Poses et déposes, en une requête UNION. Rend (sql, params) ou
    (None, None) si aucune source n'existe.

    Colonnes : oid, type_cle, sens (monte / demonte), origine (changement /
    demarrage), dt, machine, dossier, operateur, operation, compteur, sid
    (saisie), conforme, autre_oid (l'outil d'en face dans un changement)."""
    codes = list(ref.codes_par_type(conn).keys())
    morceaux, params = [], []

    def filtres(col_oid: str) -> str:
        cond = ""
        if type_cle is not None:
            cond += " AND o.type_cle = ?"
            params.append(type_cle)
        if outil_id is not None:
            cond += f" AND {col_oid} = ?"
            params.append(outil_id)
        return cond

    if codes:
        ph = ",".join("?" for _ in codes)
        for sens, col, autre in (("monte", "outil_apres_id", "outil_avant_id"),
                                 ("demonte", "outil_avant_id", "outil_apres_id")):
            params.extend(codes)
            cond = filtres(f"pd.{col}")
            morceaux.append(
                f"""SELECT pd.{col} AS oid, o.type_cle AS type_cle, '{sens}' AS sens,
                           'changement' AS origine, pd.date_operation AS dt,
                           pd.machine AS machine, pd.no_dossier AS dossier,
                           pd.operateur AS operateur, pd.operation AS operation,
                           pd.metrage_compteur AS compteur, pd.id AS sid,
                           NULL AS conforme, pd.{autre} AS autre_oid
                    FROM production_data pd
                    JOIN outils o ON o.id = pd.{col}
                    WHERE pd.operation_code IN ({ph})
                      AND COALESCE(pd.est_annule, 0) = 0{cond}"""
            )
    if ref._table_existe(conn, "outils_demarrage"):
        cond = filtres("od.outil_id")
        morceaux.append(
            f"""SELECT od.outil_id AS oid, o.type_cle AS type_cle, 'monte' AS sens,
                       'demarrage' AS origine,
                       COALESCE(pd.date_operation, od.date_operation) AS dt,
                       COALESCE(pd.machine, od.machine) AS machine,
                       COALESCE(pd.no_dossier, od.no_dossier) AS dossier,
                       COALESCE(pd.operateur, od.cree_par) AS operateur,
                       pd.operation AS operation, NULL AS compteur,
                       od.saisie_id AS sid, od.conforme AS conforme, NULL AS autre_oid
                FROM outils_demarrage od
                JOIN outils o ON o.id = od.outil_id
                LEFT JOIN production_data pd ON pd.id = od.saisie_id
                WHERE COALESCE(pd.est_annule, 0) = 0{cond}"""
        )
    if not morceaux:
        return None, None
    return " UNION ALL ".join(morceaux), params


def _lire_evenements(conn, type_cle: Optional[str] = None, *, ordre: str = "DESC",
                     limite: Optional[int] = None) -> List[sqlite3.Row]:
    sql, params = _evenements_sql(conn, type_cle)
    if not sql:
        return []
    fin = f" LIMIT {int(limite)}" if limite else ""
    try:
        return conn.execute(
            f"SELECT * FROM ({sql}) WHERE oid IS NOT NULL "
            f"ORDER BY dt {ordre}, sid {ordre}, sens {'ASC' if ordre == 'DESC' else 'DESC'}{fin}",
            params,
        ).fetchall()
    except sqlite3.Error:
        return []


def _en_place(evenements_asc) -> Dict[tuple, Dict[int, Any]]:
    """Ce qui est monté sur chaque machine, nature par nature, en rejouant
    les saisies dans l'ordre.

    - Un démarrage de dossier confirme le jeu d'outils de la fiche : il
      remplace tout ce qu'un démarrage précédent avait posé sur la machine,
      quelle qu'en soit la nature (un sheeter confirmé avec les plaques part
      avec elles).
    - Un changement d'outil retire l'outil démonté et ajoute l'outil monté.

    Rend {(machine, type_cle): {outil_id: événement de pose}}. Avant cette
    règle, une plaque restait « en place » tant qu'aucune saisie ne la
    démontait — et le démarrage ne démonte jamais rien."""
    etat: Dict[tuple, Dict[int, Any]] = {}
    dernier_demarrage: Dict[str, Any] = {}
    for r in evenements_asc:
        machine = (r["machine"] or "").strip()
        if not machine:
            continue
        monte = etat.setdefault((machine, r["type_cle"]), {})
        oid = int(r["oid"])
        if r["origine"] == "demarrage":
            # Les lignes d'un même démarrage arrivent ensemble : la première
            # retire de la machine ce que les démarrages précédents y avaient
            # posé, les suivantes complètent le jeu.
            if dernier_demarrage.get(machine) != r["sid"]:
                dernier_demarrage[machine] = r["sid"]
                for (m, _t), jeu in etat.items():
                    if m != machine:
                        continue
                    for k in [k for k, ev in jeu.items() if ev["origine"] == "demarrage"]:
                        del jeu[k]
            monte[oid] = r
        elif r["sens"] == "demonte":
            monte.pop(oid, None)
        else:
            monte[oid] = r
    return {cle: jeu for cle, jeu in etat.items() if jeu}


def _usage_par_outil(conn, type_cle: str) -> Dict[int, Dict[str, Any]]:
    rows = _lire_evenements(conn, type_cle, ordre="ASC")
    en_place = {
        oid for jeu in _en_place(rows).values() for oid in jeu
    }
    usage: Dict[int, Dict[str, Any]] = {}
    for r in reversed(rows):  # du plus récent au plus ancien
        u = usage.setdefault(int(r["oid"]), {
            "nb_poses": 0, "derniere_pose": None, "machine": None, "dossier": None,
            "en_place": int(r["oid"]) in en_place,
        })
        if r["sens"] == "monte":
            u["nb_poses"] += 1
            if not u["derniere_pose"]:
                u["derniere_pose"] = r["dt"]
                u["machine"] = r["machine"]
                u["dossier"] = r["dossier"]
    return usage


# ── API du service ───────────────────────────────────────────────────────

def natures(conn) -> List[Dict[str, Any]]:
    """Les natures actives, avec le nombre d'outils locaux à valider."""
    sortie = []
    icones = {}
    try:
        if "icone" in ref._colonnes(conn, ref.TABLE_TYPES):
            icones = {r["cle"]: (r["icone"] or "").strip()
                      for r in conn.execute(f"SELECT cle, icone FROM {ref.TABLE_TYPES}")}
    except sqlite3.Error:
        icones = {}
    for t in ref.list_types(conn):
        sortie.append({
            "cle": t["cle"],
            "label": t["label"],
            "label_pluriel": t["label_pluriel"],
            "nb_a_valider": ref.compter_a_valider(conn, t["cle"]),
            # Migration `outil_types_icone` ; vide = pictogramme générique.
            "icone": icones.get(t["cle"]) or None,
        })
    return sortie


def parc(conn, type_cle: str) -> Dict[str, Any]:
    """Tous les outils d'une nature : référentiel local + RVGI, fusionnés."""
    type_info = ref.get_type(conn, type_cle)
    if not type_info or not type_info["actif"]:
        raise ValueError("Nature d'outil inconnue.")
    rvgi = _lire_rvgi(type_info)
    usage = _usage_par_outil(conn, type_cle)
    locaux = ref.list_outils(conn, type_cle=type_cle, inclure_inactifs=True, limite=2000)

    outils: List[Dict[str, Any]] = []
    vus = set()
    for o in locaux:
        cle = o["numero"].lower()
        vus.add(cle)
        r = rvgi["lignes"].get(cle)
        outils.append({
            "id": o["id"],
            "numero": o["numero"],
            "label": o["label"],
            "actif": o["actif"],
            "a_valider": o["a_valider"],
            "local": True,
            "rvgi": r[1] if r else None,
            "usage": usage.get(o["id"]),
            "cree_par": o["cree_par"],
            "created_at": o["created_at"],
        })
    for cle, (numero, infos) in rvgi["lignes"].items():
        if cle in vus:
            continue
        outils.append({
            "id": None, "numero": numero, "label": None,
            "actif": True, "a_valider": False, "local": False,
            "rvgi": infos, "usage": None, "cree_par": None, "created_at": None,
        })
    return {
        "type": {
            "cle": type_info["cle"],
            "label": type_info["label"],
            "label_pluriel": type_info["label_pluriel"],
        },
        "rvgi": {
            "disponible": rvgi["disponible"],
            "source": bool(rvgi["table"]),
            "colonnes": rvgi["colonnes"],
        },
        "outils": outils,
    }


def historique(conn, outil_id: int) -> Dict[str, Any]:
    """Poses et déposes d'un outil du référentiel local, du plus récent au
    plus ancien."""
    outil = ref.get_outil(conn, outil_id)
    if not outil:
        raise ValueError("Outil introuvable.")
    sql, params = _evenements_sql(conn, outil["type_cle"], outil_id=outil["id"])
    evenements: List[Dict[str, Any]] = []
    if sql:
        try:
            rows = conn.execute(
                f"SELECT * FROM ({sql}) ORDER BY dt DESC, sid DESC LIMIT 500", params
            ).fetchall()
        except sqlite3.Error:
            rows = []
        for r in rows:
            evenements.append({
                "date": r["dt"],
                "sens": r["sens"],
                "origine": r["origine"],
                "machine": r["machine"],
                "dossier": r["dossier"],
                "operateur": r["operateur"],
                "operation": r["operation"],
                "compteur": r["compteur"],
                "conforme": (None if r["conforme"] is None else bool(r["conforme"])),
            })
    return {"outil": outil, "evenements": evenements}


def derniers(conn, limite: int = 300) -> Dict[str, Any]:
    """Vue « Derniers utilisés » : ce qui est monté maintenant sur chaque
    machine, et le journal des poses toutes natures confondues.

    Seules les natures actives entrent. Une nature sans aucune saisie n'a
    simplement pas de ligne : elle apparaîtra dès sa première pose saisie."""
    types = {t["cle"]: t for t in natures(conn)}
    rows = [r for r in _lire_evenements(conn, ordre="ASC") if r["type_cle"] in types]

    ids = {int(r["oid"]) for r in rows} | {int(r["autre_oid"]) for r in rows if r["autre_oid"]}
    outils: Dict[int, Dict[str, Any]] = {}
    if ids:
        ph = ",".join("?" for _ in ids)
        for o in conn.execute(
            f"SELECT id, type_cle, numero, label FROM {ref.TABLE} WHERE id IN ({ph})", list(ids)
        ).fetchall():
            outils[int(o["id"])] = {"numero": o["numero"], "label": o["label"]}

    def nature(cle: str) -> Dict[str, Any]:
        t = types.get(cle) or {}
        return {"cle": cle, "label": t.get("label") or cle, "icone": t.get("icone")}

    def pose(r) -> Dict[str, Any]:
        o = outils.get(int(r["oid"]), {})
        autre = outils.get(int(r["autre_oid"])) if r["autre_oid"] else None
        return {
            "date": r["dt"],
            "nature": nature(r["type_cle"]),
            "outil_id": int(r["oid"]),
            "numero": o.get("numero"),
            "label": o.get("label"),
            "remplace": autre.get("numero") if autre else None,
            "origine": r["origine"],
            "machine": r["machine"],
            "dossier": r["dossier"],
            "operateur": r["operateur"],
            "conforme": (None if r["conforme"] is None else bool(r["conforme"])),
        }

    # En place maintenant, machine par machine, natures dans l'ordre du référentiel.
    ordre_types = list(types)
    par_machine: Dict[str, List[Dict[str, Any]]] = {}
    for (machine, type_cle), jeu in _en_place(rows).items():
        for r in jeu.values():
            par_machine.setdefault(machine, []).append(pose(r))
    en_place = [
        {"machine": m, "outils": sorted(
            lst, key=lambda p: (ordre_types.index(p["nature"]["cle"]), p["numero"] or ""))}
        for m, lst in sorted(par_machine.items())
    ]

    journal = [pose(r) for r in reversed(rows) if r["sens"] == "monte"][: max(1, min(int(limite), 1000))]
    return {
        "en_place": en_place,
        "journal": journal,
        "natures": [nature(c) for c in ordre_types],
        "machines": sorted({(r["machine"] or "").strip() for r in rows if (r["machine"] or "").strip()}),
    }
