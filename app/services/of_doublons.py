"""Un même OF écrit deux fois (22/12/2026).

Les ADV créent un OF dans Access ou dans MySifa, et importent des PDF : le même
OF arrivait deux fois dès que son numéro n'était pas écrit pareil
(« 9933031/L1 » / « 9933031 - L1 », « 9933044 + stock » / « 9933044+stock »).

- `cle_numero` : une seule clé pour un numéro, quelle que soit sa ponctuation.
- `trouver_of` : l'OF qui porte déjà ce numéro (pont, import PDF, création).
- `paires` : doublons POSSIBLES, montrés à l'ADV. Rien n'est réuni sans un clic.
- `reunir` : garde un OF, y reporte ce que l'autre a en plus, retire l'autre.

Le numéro retiré reste connu (`of_numeros_alias`) : sans cela le pont Access
recréerait l'OF au passage suivant.
"""
from __future__ import annotations

import json
import re
import unicodedata
from typing import Any, Dict, List, Optional

_JETON = re.compile(r"\(\d+\)|l\d+(?:~\d+)?|[a-z]+|\d+")
_COMMANDE = re.compile(r"(?<!\d)99\d{5}(?!\d)")
_PRODUIT = re.compile(r"^\s*(\d+/\d{4})(?!\d)")
# Ces mots font un autre OF, même à quantité égale.
_GENRES = ("reliquat", "solde", "nc")


def _sans_accent(v: Any) -> str:
    t = unicodedata.normalize("NFD", str(v or "").lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def _jetons(numero: Any) -> List[str]:
    t = _sans_accent(numero)
    t = re.sub(r"(?<![a-z])(?:lignes?|l)\s*(\d+)", r"l\1", t)
    # « L1-3 », « L1 à L3 » : une plage, pas les lignes 1 et 3.
    t = re.sub(r"(l\d+)\s*(?:-|\ba\b)\s*l?(\d+)(?!\d)", r"\1~\2", t)
    return [j for j in _JETON.findall(t) if j != "et"]


def cle_numero(numero: Any) -> str:
    """« 9933031/L1 » = « 9933031 - L1 » = « 9933031 ligne 1 ». Les suffixes
    « (2) » et les mots comptent : « Reliquat 9932056 » n'est pas « 9932056 »."""
    return " ".join(_jetons(numero))


def _cle_stricte(numero: Any) -> str:
    return re.sub(r"\s+", " ", str(numero or "").strip()).lower()


def produit(of: Dict[str, Any]) -> Optional[str]:
    """Clé produit, dans la référence ou dans `format` (le pont l'y range)."""
    for champ in ("reference", "format"):
        m = _PRODUIT.match(str(of.get(champ) or ""))
        if m:
            return m.group(1)
    return None


def trouver_of(conn, numero: Any, ref_produit: Any = None, depuis_access: bool = False) -> List[Dict[str, Any]]:
    """Les OF qui portent ce numéro : écrit pareil d'abord ; sinon écrit
    autrement ou réuni sous un autre numéro, sauf si le produit diffère.

    `depuis_access` : deux numéros d'Access qui ne diffèrent que d'un point
    (« 9930906 », « 9930906. ») y sont deux OF ; on ne les confond pas."""
    strict, cle = _cle_stricte(numero), cle_numero(numero)
    if not strict:
        return []
    lignes = [dict(r) for r in conn.execute(
        "SELECT id, of_numero, reference, format, pdf_filename, date_import, source FROM of_imports "
        "WHERE COALESCE(of_numero,'') <> ''")]
    exacts = [r for r in lignes if _cle_stricte(r["of_numero"]) == strict]
    if exacts or not cle:
        return exacts
    try:
        alias = {int(r[0]) for r in conn.execute("SELECT of_id FROM of_numeros_alias WHERE cle = ?", (cle,))}
    except Exception:
        alias = set()
    voulu = produit({"reference": ref_produit})
    return [r for r in lignes
            if (r["id"] in alias or (cle_numero(r["of_numero"]) == cle
                                     and not (depuis_access and r["source"] == "access")))
            and not (voulu and produit(r) and produit(r) != voulu)]


def _jour(v: Any) -> str:
    t = str(v or "").strip()
    m = re.match(r"^(\d{2})/(\d{2})/(\d{4})", t)
    if m:
        return "%s-%s-%s" % (m.group(3), m.group(2), m.group(1))
    return t[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", t) else ""


def _semblables(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """Même produit et même quantité sont déjà acquis."""
    # Les deux existent dans Access : ce sont deux OF, Access fait foi.
    if a.get("source") == "access" and b.get("source") == "access":
        return False
    ja, jb = a["_jetons"], b["_jetons"]
    # Un suffixe « (2) » est posé exprès : second OF de la même ligne.
    if [j for j in ja if j[0] == "("] != [j for j in jb if j[0] == "("]:
        return False
    if ja and jb and any((g in ja) != (g in jb) for g in _GENRES):
        return False
    la, lb = ({j for j in js if re.match(r"l\d", j)} for js in (ja, jb))
    if la and lb and not la & lb:
        return False
    if ja and ja == jb:
        return True
    ca, cb = a["_commandes"], b["_commandes"]
    if ca and cb:
        return bool(ca & cb)
    # Un numéro sans commande lisible (vide, « Stock », faute de frappe) : il
    # faut alors le même délai.
    return bool(a["_delai"]) and a["_delai"] == b["_delai"]


def _preparer(o: Dict[str, Any]) -> Dict[str, Any]:
    o["_jetons"] = _jetons(o["of_numero"])
    o["_commandes"] = set(_COMMANDE.findall(str(o["of_numero"] or "")))
    o["_delai"] = _jour(o["delai_client"])
    return o


def _nombre(v: Any) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _lignes(numero: Any) -> set:
    return {j for j in _jetons(numero) if re.match(r"l\d", j)}


def dossiers_autre_ligne(conn, of_id: int, numero: Any) -> List[str]:
    """Dossiers reliés à l'OF mais qui nomment une autre ligne de commande : un
    PDF au numéro coupé (« 9932980 ») a attiré ceux de toute la commande."""
    voulu = _lignes(numero)
    if not voulu:
        return []
    refs = [r[0] for r in conn.execute(
        "SELECT reference FROM planning_entries WHERE of_import_id = ? OR id IN "
        "(SELECT planning_entry_id FROM planning_of_links WHERE of_import_id = ?) ORDER BY id", (of_id, of_id))]
    return [r for r in refs if _lignes(r) and not _lignes(r) & voulu]


def autre_machine(a: Any, b: Any) -> bool:
    from app.services.fiche_choix import cle_machine
    ca, cb = cle_machine(a), cle_machine(b)
    return bool(ca and cb and ca != cb)


def _meme_arrondi(a: Any, b: Any) -> bool:
    """Le PDF imprime « 19,8 » là où Access envoie 19,757."""
    if not all(isinstance(x, (int, float)) for x in (a, b)):
        return False
    return abs(a - b) <= max(0.1, 0.02 * max(abs(a), abs(b))) if a % 1 or b % 1 else a == b


def adoptable_par_access(conn, numero: Any, reference: Any, format_: Any, quantite: Any,
                         delai: Any, machine: Any = None) -> Optional[Dict[str, Any]]:
    """Un OF d'Access au numéro inconnu : l'OF déjà importé qu'il doit compléter.

    Même produit, même quantité, même délai, même machine, numéro vide ou plus court que celui
    d'Access, jamais vu dans Access, et SEUL dans ce cas. Au moindre doute rien :
    l'OF est créé et la paire reste signalée « Doublon possible »."""
    neuf = _preparer({"of_numero": numero, "reference": reference, "format": format_,
                      "delai_client": delai, "source": "access"})
    p, q = produit(neuf), _nombre(quantite)
    if not p or q <= 0 or not neuf["_delai"] or not neuf["_jetons"]:
        return None
    try:
        # `access_brut` garde tous les numéros reçus : un OF qu'Access connaît
        # déjà sous son propre numéro n'est pas celui-ci.
        connus = {cle_numero(r[0]) for r in conn.execute("SELECT cle FROM access_brut WHERE source = 'of'")}
    except Exception:
        connus = set()
    trouves = []
    for r in conn.execute("SELECT id, of_numero, reference, format, qte_etiquettes, delai_client, source, "
                          "machine, imported_by, pdf_filename, date_import FROM of_imports WHERE qte_etiquettes = ?", (q,)):
        o = _preparer(dict(r))
        if o["source"] == "access" or o["imported_by"] == "access_bridge" or produit(o) != p:
            continue
        if o["_delai"] != neuf["_delai"] or not set(o["_jetons"]) < set(neuf["_jetons"]):
            continue
        if o["_jetons"] and cle_numero(o["of_numero"]) in connus:
            continue
        if autre_machine(o["machine"], machine) or dossiers_autre_ligne(conn, o["id"], numero):
            continue
        if _semblables(o, neuf):
            trouves.append(o)
    return trouves[0] if len(trouves) == 1 else None


def paires(conn) -> List[Dict[str, int]]:
    """[{a, b}] : doublons possibles, hors paires écartées et OF tous deux
    terminés (l'affaire est close, les réunir n'apporterait rien)."""
    groupes: Dict[tuple, List[Dict[str, Any]]] = {}
    for r in conn.execute("SELECT id, of_numero, reference, format, qte_etiquettes, delai_client, "
                          "source, COALESCE(termine,0) AS termine FROM of_imports "
                          "WHERE COALESCE(qte_etiquettes,0) > 0 ORDER BY id"):
        o = dict(r)
        p = produit(o)
        if not p:
            continue
        groupes.setdefault((p, float(o["qte_etiquettes"])), []).append(_preparer(o))
    try:
        ecartees = {(int(r[0]), int(r[1])) for r in conn.execute("SELECT of_a, of_b FROM of_doublons_ecartes")}
    except Exception:
        ecartees = set()
    out = []
    for ofs in groupes.values():
        for i, a in enumerate(ofs):
            for b in ofs[i + 1:]:
                if a["termine"] and b["termine"]:
                    continue
                if (a["id"], b["id"]) not in ecartees and _semblables(a, b):
                    out.append({"a": a["id"], "b": b["id"]})
    # « 9932128/L1 (2) » saisi dans MySifa face au « 9932128 - L1 » d'Access, avec
    # une autre quantité : second OF voulu, ou le même saisi avec un écart.
    tous = [o for (p, _q), ofs in groupes.items() for o in ofs if not o["termine"] and o.update(_p=p) is None]
    par_cle: Dict[tuple, List[Dict[str, Any]]] = {}
    for o in tous:
        if o["source"] != "mysifa" and o["_jetons"]:
            par_cle.setdefault((o["_p"], " ".join(o["_jetons"])), []).append(o)
    for a in tous:
        m = re.match(r"^(.*\S)\s*\(\d+\)$", str(a["of_numero"] or "").strip())
        if a["source"] != "mysifa" or not m:
            continue
        for b in par_cle.get((a["_p"], cle_numero(m.group(1))), []):
            x, y = sorted((a["id"], b["id"]))
            if a["qte_etiquettes"] != b["qte_etiquettes"] and (x, y) not in ecartees:
                out.append({"a": x, "b": y})
    return out


def paires_sures(conn, connues: Optional[List[Dict[str, int]]] = None) -> List[Dict[str, Any]]:
    """Les paires qu'on peut réunir en groupe : un OF d'Access et un seul autre,
    même délai, et un numéro qui prolonge l'autre (ou vide)."""
    toutes = paires(conn) if connues is None else connues
    n: Dict[int, int] = {}
    for p in toutes:
        for i in (p["a"], p["b"]):
            n[i] = n.get(i, 0) + 1
    out = []
    for p in toutes:
        if n[p["a"]] > 1 or n[p["b"]] > 1:
            continue
        a, b = (_preparer(dict(conn.execute("SELECT * FROM of_imports WHERE id=?", (i,)).fetchone()))
                for i in (p["a"], p["b"]))
        if (a["imported_by"] == "access_bridge") == (b["imported_by"] == "access_bridge"):
            continue
        ja, jb = set(a["_jetons"]), set(b["_jetons"])
        if a["qte_etiquettes"] == b["qte_etiquettes"] and a["_delai"] and a["_delai"] == b["_delai"] and (ja <= jb or jb <= ja):
            out.append({"a": a, "b": b})
    return out


def numero_retenu(garde: Any, retire: Any) -> str:
    """Le plus complet des deux quand l'un prolonge l'autre (« 9932980 » →
    « 9932980 - L12 ») ; sinon celui de l'OF gardé."""
    g, r = str(garde or "").strip(), str(retire or "").strip()
    if not g:
        return r
    jg, jr = set(_jetons(g)), set(_jetons(r))
    return r if jg < jr else g


# Colonnes jamais reportées de l'OF retiré.
_HORS_REPORT = frozenset({
    "id", "of_numero", "date_import", "imported_by", "statut", "source", "cree_par", "cree_le",
    "valide", "valide_par", "valide_at", "champs_manuels", "champs_corriges", "invalide_at",
    "invalide_motif", "pdf_filename", "rvgi_maj_le", "termine", "termine_par", "termine_le",
})


def _vide(v: Any) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def _nb_dossiers(conn, of_id: int) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM (SELECT id FROM planning_entries WHERE of_import_id = ? "
        "UNION SELECT planning_entry_id FROM planning_of_links WHERE of_import_id = ?)",
        (of_id, of_id)).fetchone()[0]


def garde_conseille(conn, a: Dict[str, Any], b: Dict[str, Any]) -> int:
    """Celui qui est au planning, puis celui qui a un PDF, puis le premier."""
    return int(max((a, b), key=lambda o: (_nb_dossiers(conn, o["id"]),
                                          bool(o.get("pdf_filename")), -int(o["id"])))["id"])


def _mieux(champ: str, garde: Any, retire: Any) -> bool:
    """Le pont range parfois le numéro dans `reference` et le produit dans
    `format` : la vraie valeur de l'autre OF vaut mieux."""
    g, r = bool(_PRODUIT.match(str(garde))), bool(_PRODUIT.match(str(retire)))
    return (r and not g) if champ == "reference" else (g and not r)


def ecarts(garde: Dict[str, Any], retire: Dict[str, Any]) -> Dict[str, List[str]]:
    """Ce que la réunion ferait : `repris` (vide chez le gardé), `perdus`
    (remplis des deux côtés et différents : le gardé l'emporte)."""
    from app.services.documents_verite import valeur_differente
    repris, perdus = [], []
    for c, v in retire.items():
        if c.startswith("_") or c in _HORS_REPORT or c not in garde or _vide(v):
            continue
        if _vide(garde[c]) or (c in ("reference", "format") and _mieux(c, garde[c], v)):
            repris.append(c)
        elif c in ("reference", "format") and produit(garde) == produit(retire):
            continue
        elif c in ("delai_client", "date_creation") and _jour(garde[c]) == _jour(v):
            continue
        elif valeur_differente(garde[c], v) and not _meme_arrondi(garde[c], v):
            perdus.append(c)
    return {"repris": repris, "perdus": perdus}


def reunir(conn, garde_id: int, retire_id: int, qui: Optional[str], maintenant: str) -> Dict[str, Any]:
    """Réunit deux OF. Ne committe pas : tout passe, ou rien."""
    from app.services.documents_verite import appliquer_maj, champs_manuels, marquer_champs_manuels

    g = conn.execute("SELECT * FROM of_imports WHERE id=?", (garde_id,)).fetchone()
    r = conn.execute("SELECT * FROM of_imports WHERE id=?", (retire_id,)).fetchone()
    if g is None or r is None or garde_id == retire_id:
        raise ValueError("OF introuvable.")
    garde, retire = dict(g), dict(r)
    repris = ecarts(garde, retire)["repris"]
    numero = numero_retenu(garde["of_numero"], retire["of_numero"])

    # La ligne retirée reste lisible en entier : le geste ne se défait pas seul.
    conn.execute("INSERT INTO of_doublons_reunis (garde_id, retire_id, retire_json, par, le) VALUES (?,?,?,?,?)",
                 (garde_id, retire_id, json.dumps(retire, ensure_ascii=False, default=str), qui, maintenant))

    maj = {c: retire[c] for c in repris}
    if numero != (garde["of_numero"] or ""):
        maj["of_numero"] = numero
    if retire.get("termine") and not garde.get("termine"):
        maj.update({c: retire.get(c) for c in ("termine", "termine_par", "termine_le") if c in garde})
    appliquer_maj(conn, "of_imports", garde_id, maj, origine="doublon", auteur=qui, proteger_manuels=False)
    # Une valeur saisie par un humain le reste ; une valeur d'Access continue
    # de suivre Access.
    marquer_champs_manuels(conn, "of_imports", garde_id, set(repris) & champs_manuels(r))
    pdf_repris = _vide(garde.get("pdf_filename")) and not _vide(retire.get("pdf_filename"))
    if pdf_repris:
        conn.execute("UPDATE of_imports SET pdf_filename=?, date_import=?, imported_by=? WHERE id=?",
                     (retire["pdf_filename"], retire["date_import"], retire["imported_by"], garde_id))

    _deplacer_dossiers(conn, garde_id, retire_id)
    # Un scan se relie aussi par le numéro écrit : celui qui disparaît.
    ancien = _cle_stricte(retire["of_numero"])
    if ancien and ancien != _cle_stricte(numero) and not conn.execute(
            "SELECT 1 FROM of_imports WHERE id NOT IN (?,?) AND LOWER(TRIM(of_numero))=?",
            (garde_id, retire_id, ancien)).fetchone():
        try:
            conn.execute("UPDATE produit_documents SET of_import_id=? WHERE of_import_id IS NULL "
                         "AND LOWER(TRIM(of_numero))=?", (garde_id, ancien))
        except Exception as e:
            if "no such" not in str(e):
                raise
    for table in ("produit_documents", "mp_mouvements", "produit_series", "of_scan_lectures"):
        try:
            conn.execute(f"UPDATE OR IGNORE {table} SET of_import_id=? WHERE of_import_id=?", (garde_id, retire_id))
        except Exception as e:
            if "no such" not in str(e):
                raise
    try:
        # Même commande des deux côtés : celle de l'OF gardé suffit.
        conn.execute("UPDATE OR IGNORE rvgi_rattachements SET objet_id=? WHERE objet='of' AND objet_id=?",
                     (garde_id, retire_id))
        conn.execute("DELETE FROM rvgi_rattachements WHERE objet='of' AND objet_id=?", (retire_id,))
    except Exception as e:
        if "no such" not in str(e):
            raise
    conn.execute("UPDATE documents_valeurs_historique SET doc_id=? WHERE table_nom='of_imports' AND doc_id=?",
                 (garde_id, retire_id))

    conn.execute("UPDATE of_numeros_alias SET of_id=? WHERE of_id=?", (garde_id, retire_id))
    for n in (garde["of_numero"], retire["of_numero"]):
        cle = cle_numero(n)
        if cle and cle != cle_numero(numero):
            conn.execute("INSERT OR REPLACE INTO of_numeros_alias (cle, of_id, numero, le) VALUES (?,?,?,?)",
                         (cle, garde_id, n, maintenant))
    conn.execute("DELETE FROM of_doublons_ecartes WHERE of_a=? OR of_b=?", (retire_id, retire_id))
    if {garde.get("source"), retire.get("source")} == {"mysifa", "access"}:
        # La saisie MySifa d'un côté, celle d'Access de l'autre : on les compare.
        from app.services.of_comparaison import noter
        noter(conn, garde_id, *((garde, retire) if garde["source"] == "mysifa" else (retire, garde)))
    conn.execute("DELETE FROM of_imports WHERE id=?", (retire_id,))
    return {"id": garde_id, "of_numero": numero, "repris": repris,
            "numero_retire": retire["of_numero"],
            "pdf_a_archiver": None if pdf_repris else retire.get("pdf_filename")}


def _deplacer_dossiers(conn, garde_id: int, retire_id: int) -> None:
    """Les dossiers de l'OF retiré passent à l'OF gardé, à la même place."""
    for l in conn.execute("SELECT id, planning_entry_id, position FROM planning_of_links WHERE of_import_id=?",
                          (retire_id,)).fetchall():
        deja = conn.execute("SELECT id, position FROM planning_of_links WHERE planning_entry_id=? AND of_import_id=?",
                            (l["planning_entry_id"], garde_id)).fetchone()
        if deja:
            conn.execute("UPDATE planning_of_links SET position=? WHERE id=?",
                         (min(deja["position"] or 0, l["position"] or 0), deja["id"]))
            conn.execute("DELETE FROM planning_of_links WHERE id=?", (l["id"],))
        else:
            conn.execute("UPDATE planning_of_links SET of_import_id=? WHERE id=?", (garde_id, l["id"]))
    # Un simple UPDATE ne déclenche pas la synchro de la colonne.
    conn.execute("UPDATE planning_entries SET of_import_id=? WHERE of_import_id=?", (garde_id, retire_id))


def origine(of: Dict[str, Any]) -> str:
    """D'où vient l'OF, en clair, pour la liste."""
    qui = str(of.get("imported_by") or "").strip()
    par = " par " + qui if qui and qui != "access_bridge" else ""
    if of.get("source") == "mysifa":
        return "Créé dans MySifa" + par
    if par and str(of.get("pdf_filename") or "").strip():
        return "PDF importé" + par
    return "Créé dans Access"
