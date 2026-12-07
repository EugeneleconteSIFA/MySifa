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

Deux choses s'ajoutent à la fiche d'un outil :
- son état (neuf, en service, usé, HS), constaté à la main dans
  `outils_etats` : aucune source ne le connaît ;
- les commentaires qu'on en a laissés : ceux des conducteurs au changement
  d'outil (débarrassés de la trace automatique de SaisieProd) et ceux
  écrits sur la fiche.

Le référentiel s'édite dans Paramètres, RVGI ne s'écrit jamais. Seul le
constat d'état écrit ici (`constater`).
"""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional

from config import ETAT_HS, ETAT_VALIDE, OUTIL_REMISE, outil_etats
from app.services import outils as ref
from app.services import outils_metrage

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
    (saisie), conforme, autre_oid (l'outil d'en face dans un changement),
    rang (au démarrage : 1 pour le premier outil de la fiche, 2 pour le second)."""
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
                           NULL AS conforme, pd.{autre} AS autre_oid, NULL AS rang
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
                       od.saisie_id AS sid, od.conforme AS conforme, NULL AS autre_oid,
                       od.rang AS rang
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


def _en_place(evenements_asc) -> Dict[tuple, Dict[str, Any]]:
    """L'outil en place sur chaque machine, nature par nature : la DERNIÈRE
    pose saisie. Une machine porte une référence par nature d'outil.

    - Démarrage d'un dossier : l'outil de rang 1 de la fiche. Une fiche peut
      prévoir un second outil de la même nature (deux plaques) ; il est rendu
      à part, en `seconde`, et ne remplace pas le premier.
    - Changement d'outil : l'outil monté. Un démontage sans outil monté vide
      la place.

    Rend {(machine, type_cle): {"pose": événement, "seconde": événement|None}}.
    Deux règles précédentes ont été abandonnées le 07/12/2026 : « en place
    tant que pas démonté » (des dizaines de plaques en place), puis « un
    démarrage remplace les outils du démarrage précédent » (un changement
    d'outil restait en place pour toujours à côté des suivants)."""
    etat: Dict[tuple, Dict[str, Any]] = {}
    for r in evenements_asc:
        machine = (r["machine"] or "").strip()
        if not machine:
            continue
        cle = (machine, r["type_cle"])
        cur = etat.get(cle)
        if r["origine"] == "demarrage":
            rang = r["rang"] or 1
            meme_saisie = cur is not None and cur["pose"]["sid"] == r["sid"]
            if rang > 1:
                if meme_saisie:
                    cur["seconde"] = r
                else:  # second outil sans premier : il tient la place
                    etat[cle] = {"pose": r, "seconde": None}
            elif meme_saisie and (cur["pose"]["rang"] or 1) > 1:
                etat[cle] = {"pose": r, "seconde": cur["pose"]}
            else:
                etat[cle] = {"pose": r, "seconde": None}
        elif r["sens"] == "monte":
            etat[cle] = {"pose": r, "seconde": None}
        elif cur is not None and int(cur["pose"]["oid"]) == int(r["oid"]) and not r["autre_oid"]:
            del etat[cle]
    return etat


def _usage_par_outil(conn, type_cle: str) -> Dict[int, Dict[str, Any]]:
    rows = _lire_evenements(conn, type_cle, ordre="ASC")
    en_place = set()
    for place in _en_place(rows).values():
        en_place.add(int(place["pose"]["oid"]))
        if place["seconde"] is not None:
            en_place.add(int(place["seconde"]["oid"]))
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


# ── Commentaires et état ─────────────────────────────────────────────────
# SaisieProd écrit sa propre trace dans le commentaire d'un changement
# d'outil (« Plaque 2710 → 2666 · compteur 8 406 988 m », ou « … remonté ·
# compteur … »), et la clôture d'un calage y ajoute « Fin de calage ·
# compteur … ». Le conducteur écrit APRÈS, séparé par « — ». Seul ce qu'il a
# écrit est un commentaire.
_TRACE_CHANGEMENT = re.compile(r"^.+ (?:→ .+|remonté) · compteur [\d\s\u00a0\u202f]+ m$")
_SEP = " — "
COMMENTAIRE_MAX = 1000


def commentaire_conducteur(texte: Any) -> Optional[str]:
    """Ce que le conducteur a écrit, sans les traces automatiques."""
    morceaux = [m.strip() for m in str(texte or "").split(_SEP)]
    reste = [m for m in morceaux if m
             and not m.startswith("Fin de calage ·")
             and not _TRACE_CHANGEMENT.match(m)]
    return _SEP.join(reste) or None


def _etats_index() -> Dict[str, Dict[str, Any]]:
    return {e["cle"]: e for e in outil_etats()}


def _commentaires_saisies(conn, outil_ids: Optional[Iterable[int]] = None,
                          type_cle: Optional[str] = None) -> Dict[int, List[Dict[str, Any]]]:
    """Commentaires des conducteurs aux changements d'outil, par outil. Un
    commentaire concerne les deux outils du geste : celui qu'on démonte (le
    plus souvent, c'est lui qui pose problème) et celui qu'on monte."""
    codes = list(ref.codes_par_type(conn).keys())
    if not codes:
        return {}
    ph = ",".join("?" for _ in codes)
    params: List[Any] = list(codes)
    cond = ""
    if outil_ids is not None:
        ids = [int(i) for i in outil_ids]
        if not ids:
            return {}
        pi = ",".join("?" for _ in ids)
        cond = f" AND (pd.outil_avant_id IN ({pi}) OR pd.outil_apres_id IN ({pi}))"
        params += ids + ids
    if type_cle is not None:
        cond += (" AND EXISTS (SELECT 1 FROM outils o WHERE o.type_cle = ?"
                 " AND o.id IN (pd.outil_avant_id, pd.outil_apres_id))")
        params.append(type_cle)
    try:
        rows = conn.execute(
            f"""SELECT pd.id, pd.date_operation, pd.machine, pd.no_dossier, pd.operateur,
                       pd.commentaire, pd.outil_avant_id, pd.outil_apres_id
                FROM production_data pd
                WHERE pd.operation_code IN ({ph}) AND COALESCE(pd.est_annule, 0) = 0
                  AND TRIM(COALESCE(pd.commentaire, '')) <> ''{cond}
                ORDER BY pd.date_operation DESC, pd.id DESC""",
            params,
        ).fetchall()
    except sqlite3.Error:
        return {}
    sortie: Dict[int, List[Dict[str, Any]]] = {}
    for r in rows:
        texte = commentaire_conducteur(r["commentaire"])
        if not texte:
            continue
        for col, moment in (("outil_avant_id", "demontage"), ("outil_apres_id", "montage")):
            if r[col]:
                sortie.setdefault(int(r[col]), []).append({
                    "date": r["date_operation"], "texte": texte, "origine": "saisie",
                    "moment": moment, "machine": r["machine"], "dossier": r["no_dossier"],
                    "auteur": r["operateur"],
                })
    return sortie


def _constats(conn, outil_ids: Optional[Iterable[int]] = None) -> Dict[int, List[sqlite3.Row]]:
    """Constats d'état et notes de la fiche, du plus récent au plus ancien."""
    if not ref._table_existe(conn, "outils_etats"):
        return {}
    sql = "SELECT * FROM outils_etats"
    params: List[Any] = []
    if outil_ids is not None:
        ids = [int(i) for i in outil_ids]
        if not ids:
            return {}
        sql += " WHERE outil_id IN (" + ",".join("?" for _ in ids) + ")"
        params = ids
    sortie: Dict[int, List[sqlite3.Row]] = {}
    for r in conn.execute(sql + " ORDER BY id DESC", params).fetchall():
        sortie.setdefault(int(r["outil_id"]), []).append(r)
    return sortie


def _constat_courant(constats: List[sqlite3.Row]) -> Optional[sqlite3.Row]:
    """Le dernier signalement HS ou remise en service (une note seule n'en
    change pas). Les états des essais d'avant le 08/12/2026 (neuf, usé…)
    sont ignorés."""
    for r in constats:
        if (r["etat"] or "") in (ETAT_HS, OUTIL_REMISE[0]):
            return r
    return None


def _ligne_saisie(conn, saisie_id: Optional[int]) -> Optional[sqlite3.Row]:
    if not saisie_id:
        return None
    try:
        return conn.execute("SELECT machine, no_dossier FROM production_data WHERE id = ?",
                            (saisie_id,)).fetchone()
    except sqlite3.Error:
        return None


def usure(intervalles: Optional[List[tuple]], constats: List[sqlite3.Row],
          seuil: Optional[float]) -> Dict[str, Any]:
    """Mètres depuis la dernière remise en service (sinon depuis le début des
    données) comparés au seuil d'usure de la nature (décision du 08/12/2026).
    Une remise en service remet le compte à zéro : l'outil a été réparé."""
    remise = next((r["created_at"] for r in constats
                   if (r["etat"] or "") == OUTIL_REMISE[0]), None)
    depuis = sum(m for (_mach, d0, _d1, m) in (intervalles or [])
                 if not remise or str(d0) >= str(remise))
    return {"metres": round(depuis), "depuis_remise": remise, "seuil": seuil,
            "depasse": bool(seuil) and depuis >= float(seuil)}


def etat_outil(constats: List[sqlite3.Row]) -> Dict[str, Any]:
    """Valide, sauf signalé HS (décision du 08/12/2026 : plus d'échelle
    d'usure). Le HS tient jusqu'à une remise en service, faite depuis MyProd."""
    index = _etats_index()
    c = _constat_courant(constats)
    if c is not None and c["etat"] == ETAT_HS:
        return {**index[ETAT_HS], "le": c["created_at"], "par": c["cree_par"],
                "motif": c["commentaire"]}
    return {**index[ETAT_VALIDE], "le": None, "par": None, "motif": None}


def _inserer_constat(conn, outil_id: int, etat: str, note: Optional[str], qui: str,
                     saisie_id: Optional[int] = None) -> None:
    cols = ["outil_id", "etat", "commentaire", "cree_par", "created_at"]
    vals: List[Any] = [outil_id, etat, note, qui or None,
                       datetime.now().strftime("%Y-%m-%dT%H:%M:%S")]
    if saisie_id and "saisie_id" in ref._colonnes(conn, "outils_etats"):
        cols.append("saisie_id")
        vals.append(saisie_id)
    conn.execute(f"INSERT INTO outils_etats ({', '.join(cols)}) VALUES "
                 f"({', '.join('?' for _ in cols)})", vals)


def _verifier_note(commentaire: Any) -> Optional[str]:
    note = str(commentaire or "").strip() or None
    if note and len(note) > COMMENTAIRE_MAX:
        raise ValueError(f"Commentaire trop long — {COMMENTAIRE_MAX} caractères au plus.")
    return note


def signaler_hs(conn, *, outil_id: int, motif: Optional[str], qui: str,
                saisie_id: Optional[int] = None) -> bool:
    """Signale un outil HS depuis SaisieProd (outil démonté d'un changement).
    Rend False sans rien écrire s'il l'est déjà : corriger le changement ne
    doit pas empiler un second signalement. Ne commite pas : l'appelant écrit
    la saisie dans la même transaction."""
    if not ref._table_existe(conn, "outils_etats"):
        return False
    note = _verifier_note(motif)
    c = _constat_courant(_constats(conn, [outil_id]).get(outil_id, []))
    if c is not None and c["etat"] == ETAT_HS:
        return False
    _inserer_constat(conn, outil_id, ETAT_HS, note, qui, saisie_id)
    return True


def constater(conn, *, type_cle: str, numero: str, etat: Optional[str],
              commentaire: Optional[str], qui: str) -> Dict[str, Any]:
    """Depuis la fiche MyProd : signaler HS, remettre en service, ou laisser
    une note. Un outil connu de RVGI seulement entre au référentiel local à
    cette occasion (il existe, il n'est pas « à valider »)."""
    type_info = ref.get_type(conn, type_cle)
    if not type_info or not type_info["actif"]:
        raise LookupError("Nature d'outil inconnue.")
    etat = (etat or "").strip() or None
    if etat is not None and etat not in (ETAT_HS, OUTIL_REMISE[0]):
        raise ValueError("État inconnu — seuls se déclarent : HS, remise en service.")
    note = _verifier_note(commentaire)
    if not etat and not note:
        raise ValueError("Signaler HS ou écrire un commentaire.")
    num = ref.normalize_numero(numero)
    outil = ref.trouver_par_numero(conn, type_cle, num)
    if not outil:
        if num.lower() not in _lire_rvgi(type_info)["lignes"]:
            raise LookupError("Outil introuvable.")
        outil = ref.resoudre(conn, type_cle=type_cle, numero=num,
                             origine=ref.ORIGINE_RVGI, cree_par=qui)
    actuel = etat_outil(_constats(conn, [outil["id"]]).get(outil["id"], []))["cle"]
    if etat == OUTIL_REMISE[0] and actuel != ETAT_HS:
        raise ValueError("Cet outil n'est pas signalé HS.")
    if etat == ETAT_HS and actuel == ETAT_HS:
        raise ValueError("Cet outil est déjà signalé HS.")
    _inserer_constat(conn, outil["id"], etat or "", note, qui)
    conn.commit()
    declare = None
    if etat:
        declare = ({"cle": etat, "label": OUTIL_REMISE[1]} if etat == OUTIL_REMISE[0]
                   else _etats_index()[etat])
    return {"outil": outil, "etat": declare}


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
    constats = _constats(conn, [o["id"] for o in locaux])
    coms = _commentaires_saisies(conn, type_cle=type_cle)
    metrage = _metrage(conn, type_info)
    seuil = type_info.get("seuil_usure_m")

    def suivi(oid: Optional[int], infos_rvgi: Optional[Dict[str, Any]],
              numero: str) -> Dict[str, Any]:
        cs = constats.get(oid, []) if oid else []
        nb = (len(coms.get(oid, [])) if oid else 0) + sum(1 for r in cs if r["commentaire"])
        if infos_rvgi and infos_rvgi.get("commentaire"):
            nb += 1
        out = {"nb_commentaires": nb}
        if metrage:
            cle = str(numero).strip().lower()
            m = metrage["par_outil"].get(cle)
            out["metrage"] = ({"total": m["total"], "saisi": m["saisi"], "fiche": m["fiche"]}
                              if m else {"total": 0, "saisi": 0, "fiche": 0})
            out["metrage"]["usure"] = usure(metrage["intervalles"].get(cle), cs, seuil)
        out["etat"] = etat_outil(cs)
        return out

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
            **suivi(o["id"], r[1] if r else None, o["numero"]),
        })
    for cle, (numero, infos) in rvgi["lignes"].items():
        if cle in vus:
            continue
        outils.append({
            "id": None, "numero": numero, "label": None,
            "actif": True, "a_valider": False, "local": False,
            "rvgi": infos, "usage": None, "cree_par": None, "created_at": None,
            **suivi(None, infos, numero),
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
        "etats": outil_etats(),
        "remise": {"cle": OUTIL_REMISE[0], "label": OUTIL_REMISE[1]},
        "seuil_usure_m": seuil,
        "metrage": outils_metrage.resume(metrage) if metrage else None,
        "outils": outils,
    }


def _metrage(conn, type_info: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Le calcul du métrage pour une nature qui s'y prête ; None sinon, ou si
    le calcul échoue : la liste des outils s'affiche quand même."""
    if not outils_metrage.est_mesurable(type_info, conn):
        return None
    try:
        return outils_metrage.calculer(conn, type_info["cle"])
    except Exception:
        return None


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
    constats = _constats(conn, [outil["id"]]).get(outil["id"], [])
    commentaires = list(_commentaires_saisies(conn, [outil["id"]]).get(outil["id"], []))
    gestes = {ETAT_HS: "Signalé HS", OUTIL_REMISE[0]: "Remis en service"}
    for r in constats:
        geste = gestes.get(r["etat"] or "")
        if not (r["commentaire"] or geste):
            continue  # ancien état d'essai sans note
        saisie = _ligne_saisie(conn, r["saisie_id"] if "saisie_id" in r.keys() else None)
        commentaires.append({
            "date": r["created_at"], "texte": r["commentaire"] or geste,
            "origine": "saisie" if saisie else "fiche",
            "moment": "demontage" if saisie else None,
            "machine": saisie["machine"] if saisie else None,
            "dossier": saisie["no_dossier"] if saisie else None,
            "auteur": r["cree_par"],
            "etat": geste if r["commentaire"] else None,
        })
    commentaires.sort(key=lambda c: str(c["date"] or ""), reverse=True)
    metrage = _metrage_outil(conn, outil, constats)
    return {
        "outil": outil,
        "evenements": evenements,
        "etat": etat_outil(constats),
        "commentaires": commentaires,
        "metrage": metrage,
    }


def _metrage_outil(conn, outil: Dict[str, Any],
                   constats: List[sqlite3.Row]) -> Optional[Dict[str, Any]]:
    type_info = ref.get_type(conn, outil["type_cle"])
    calcul = _metrage(conn, type_info)
    if not calcul:
        return None
    m = outils_metrage.pour_outil(calcul, outil["numero"])
    m["usure"] = usure(calcul["intervalles"].get(outil["numero"].strip().lower()),
                       constats, (type_info or {}).get("seuil_usure_m"))
    return m


JOURNAL_PAR_PAGE = 50


def _completer_journal(conn, rows, page_rows, pose) -> List[Dict[str, Any]]:
    """Lignes du journal, avec les mètres de chaque pose et l'état de l'outil.

    Mètres d'une pose : ceux que l'outil a reçus sur cette machine entre
    cette pose et la pose suivante de la même nature sur la machine (le
    dossier suivant, ou le changement suivant). Une pose encore en place
    court jusqu'au dernier relevé."""
    suivantes: Dict[tuple, List[str]] = {}
    for r in rows:  # ordre chronologique
        if r["sens"] == "monte":
            suivantes.setdefault(((r["machine"] or "").strip(), r["type_cle"]), []).append(str(r["dt"]))
    calculs: Dict[str, Optional[Dict[str, Any]]] = {}
    for cle in {r["type_cle"] for r in page_rows}:
        calculs[cle] = _metrage(conn, ref.get_type(conn, cle))
    constats = _constats(conn, [int(r["oid"]) for r in page_rows])
    lignes = []
    for r in page_rows:
        p = pose(r)
        calcul = calculs.get(r["type_cle"])
        p["metres"] = None
        if calcul and p["numero"]:
            mach, dt = (r["machine"] or "").strip(), str(r["dt"])
            fin = next((d for d in suivantes.get((mach, r["type_cle"]), []) if d > dt), None)
            p["metres"] = round(sum(
                m for (im, d0, _d1, m) in calcul["intervalles"].get(p["numero"].strip().lower(), [])
                if im == mach and d0 >= dt and (fin is None or d0 < fin)))
        p["etat"] = etat_outil(constats.get(int(r["oid"]), []))
        lignes.append(p)
    return lignes


def derniers(conn, *, nature: Optional[str] = None, type_cle: Optional[str] = None,
             machine: Optional[str] = None, page: int = 1,
             par_page: int = JOURNAL_PAR_PAGE) -> Dict[str, Any]:
    """Ce qui est monté maintenant sur chaque machine, et le journal des poses,
    page par page.

    - `nature` : onglet Historique d'une nature. Cartes ET journal se limitent
      à elle.
    - `type_cle` : Vue générale, filtre du journal seulement (les cartes
      gardent toutes les natures).
    - `machine` : filtre du journal.

    Seules les natures actives entrent. Une machine apparaît dès qu'un outil,
    de n'importe quelle nature, y a été saisi : l'onglet d'une nature montre
    ainsi aussi les machines où elle n'a jamais été saisie."""
    types = {t["cle"]: t for t in natures(conn)}
    if nature is not None and nature not in types:
        raise ValueError("Nature d'outil inconnue.")
    rows = [r for r in _lire_evenements(conn, ordre="ASC") if r["type_cle"] in types]

    ids = {int(r["oid"]) for r in rows} | {int(r["autre_oid"]) for r in rows if r["autre_oid"]}
    outils: Dict[int, Dict[str, Any]] = {}
    if ids:
        ph = ",".join("?" for _ in ids)
        for o in conn.execute(
            f"SELECT id, type_cle, numero, label FROM {ref.TABLE} WHERE id IN ({ph})", list(ids)
        ).fetchall():
            outils[int(o["id"])] = {"numero": o["numero"], "label": o["label"]}

    def nature_info(cle: str) -> Dict[str, Any]:
        t = types.get(cle) or {}
        return {"cle": cle, "label": t.get("label") or cle, "icone": t.get("icone")}

    def pose(r) -> Dict[str, Any]:
        o = outils.get(int(r["oid"]), {})
        autre = outils.get(int(r["autre_oid"])) if r["autre_oid"] else None
        return {
            "date": r["dt"],
            "nature": nature_info(r["type_cle"]),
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

    # En place maintenant : une ligne par nature active, pour chaque machine
    # où un outil a été saisi. Une nature sans pose dit pourquoi : pas de
    # saisie prévue dans SaisieProd, ou saisie prévue mais jamais faite.
    codes = ref.codes_par_type(conn)
    au_demarrage = {t["cle"] for t in ref.list_types(conn) if t.get("au_demarrage")}
    saisissables = set(codes.values()) | au_demarrage
    places = _en_place(rows)
    machines = sorted({m for (m, _t) in places} | {(r["machine"] or "").strip() for r in rows
                                                     if (r["machine"] or "").strip()})
    en_place = []
    for m in machines:
        lignes = []
        for cle in ([nature] if nature else types):
            place = places.get((m, cle))
            if cle not in saisissables:
                # Aucune saisie prévue : l'information n'existe pas. Une pose
                # relevée malgré tout (outil saisi sous une autre nature,
                # rangé depuis) n'est rendue qu'à titre indicatif.
                lignes.append({
                    "nature": nature_info(cle), "etat": "sans_saisie", "pose": None, "seconde": None,
                    "derniere_connue": pose(place["pose"]) if place else None,
                })
            elif place:
                lignes.append({
                    "nature": nature_info(cle), "etat": "ok", "pose": pose(place["pose"]),
                    "seconde": (outils.get(int(place["seconde"]["oid"]), {}).get("numero")
                                if place["seconde"] is not None else None),
                })
            else:
                lignes.append({
                    "nature": nature_info(cle), "etat": "non_saisi", "pose": None, "seconde": None,
                })
        en_place.append({"machine": m, "lignes": lignes})

    # Journal : les poses, de la plus récente à la plus ancienne. Les pastilles
    # de filtre ne proposent que ce qui a au moins une pose.
    poses = [r for r in reversed(rows) if r["sens"] == "monte"]
    if nature:
        poses = [r for r in poses if r["type_cle"] == nature]
    natures_journal = [c for c in types if any(r["type_cle"] == c for r in poses)]
    machines_journal = sorted({(r["machine"] or "").strip() for r in poses} - {""})
    if type_cle:
        poses = [r for r in poses if r["type_cle"] == type_cle]
    if machine:
        poses = [r for r in poses if (r["machine"] or "").strip() == machine]
    par_page = max(1, min(int(par_page or JOURNAL_PAR_PAGE), 200))
    total = len(poses)
    pages = max(1, -(-total // par_page))
    page = max(1, min(int(page or 1), pages))
    debut = (page - 1) * par_page
    lignes = _completer_journal(conn, rows, poses[debut:debut + par_page], pose)
    return {
        "en_place": en_place,
        "journal": {
            "lignes": lignes,
            "total": total, "page": page, "pages": pages, "par_page": par_page,
        },
        "natures": [nature_info(c) for c in natures_journal],
        "machines": machines_journal,
    }
