"""
Retour de prod lu sur le scan de l'OF papier (11/12/2026).

À la fin du dossier, l'atelier écrit à la main dans la colonne verte
« Consommation » de l'OF papier ; l'ADV recopie ensuite ces chiffres dans
Access, et l'OF est scanné. Le scan porte donc EXACTEMENT ce que l'ADV
recopie : le modèle lit ces cases, MySifa les propose dans les cases vertes.

Pourquoi le scan plutôt que les saisies MySifa : relevé du 11/12/2026 sur cinq
OF Cohésio de juin-juillet, le métrage écrit n'est ni le théorique (+5 à
+20 %) ni l'écart du compteur machine (-10 à -19 %), et aucune saisie ne
permet de séparer le calage. Il ne se recalcule pas, il se lit.

Une lecture par scan, gardée dans `of_scan_lectures` : rouvrir l'OF ne coûte
rien. Rien n'est écrit dans `of_imports` : l'ADV reprend, relit, enregistre.
"""
from __future__ import annotations

import base64
import json
import os
import re
from datetime import datetime
from typing import Any, Dict, Optional

# Consommation → libellé de la case sur l'OF papier.
CASES = {
    "consommation_quantite": "Quantité étiq.",
    "consommation_quantite_bobines": "Quantité bobines",
    "consommation_metrage_necessaire": "Métrage",
    "consommation_cartons": "Cartons",
    "consommation_autre_carton": "Autres cartons",
    "consommation_mandrins": "Mandrins",
    "consommation_tubes": "Tubes",
}

# Valeurs IMPRIMÉES de l'OF papier (12/12/2026) : comparées à l'OF de MySifa.
# Constat M759 + 9932338 - L3 : l'atelier a travaillé sur une version
# réimprimée (bobine de 14 000, 96 bobines) que MySifa n'a jamais reçue
# (PDF importé avant, bobine de 15 000, 90 bobines).
IMPRIME = {
    "imprime_qte_etiquettes": "Case « Quantité étiq. », colonne Théorique (imprimée) : chiffres seulement.",
    "imprime_qte_bobines": "Case « Quantité bobines », colonne Théorique (imprimée) : chiffres seulement, sans décimales nulles.",
    "imprime_metrage": "Case « Métrage », colonne Théorique (imprimée) : chiffres seulement.",
    "imprime_nb_levees": "Valeur imprimée après « Nb de levées » : chiffres seulement.",
    "imprime_conditionnement": "Texte imprimé après « Conditionnement » (ex. « Bobine de 14 000 étiquettes »), tel quel.",
    "imprime_machine": "Machine après « Machine : », telle qu'à lire au final : si l'imprimé est corrigé à la main, la valeur corrigée.",
}

_OUTIL = {
    "name": "enregistrer_retour_de_prod",
    "description": "Valeurs manuscrites de la colonne « Consommation » de l'OF.",
    "input_schema": {
        "type": "object",
        "properties": {
            **{col: {"type": ["string", "null"],
                     "description": f"Case « {lib} », colonne Consommation : chiffres seulement, null si vide ou illisible."}
               for col, lib in CASES.items()},
            **{col: {"type": ["string", "null"], "description": desc}
               for col, desc in IMPRIME.items()},
            "corrections_manuscrites": {"type": "string", "description":
                "Valeurs IMPRIMÉES barrées ou corrigées à la main hors colonne Consommation "
                "(machine, carton, matière, conditionnement…), en une phrase ; vide sinon."},
            "termine_coche": {"type": "boolean", "description": "La case « Terminé » est cochée sur le papier."},
            "remarques": {"type": "string", "description": "Ce qui est barré, douteux ou illisible, en une phrase."},
        },
        "required": list(CASES),
    },
}

_CONSIGNE = """Tu lis le scan d'un ordre de fabrication (OF) d'un fabricant d'étiquettes.

En haut à droite, un tableau a deux colonnes : « Théorique » (imprimé) et « Consommation » (cases vertes, écrites À LA MAIN après la production). Lignes : Quantité étiq., Quantité bobines, puis Métrage, puis plus bas Cartons, Autres cartons, Mandrins, Tubes.

Relève ce qui est écrit à la main dans les cases vertes de la colonne Consommation (champs `consommation_…`).

Relève aussi, À PART, les valeurs IMPRIMÉES demandées par les champs `imprime_…` (théoriques, levées, conditionnement, machine), et dans `corrections_manuscrites` ce qui, hors colonne Consommation, a été barré ou corrigé à la main.

Règles, sans exception :
1. Dans un champ `consommation_…`, ne recopie jamais la valeur imprimée de la colonne Théorique.
2. Rends les chiffres seuls, sans espace ni séparateur : « 34 020 000 » → « 34020000 », « 17 010,00 » → « 17010 ». Un point ou un trait final de stylo n'est pas un chiffre.
3. Case vide, barrée, « X », « ? » ou illisible : null, et dis-le dans `remarques`.
4. N'invente rien. En cas de doute sur un chiffre, null plutôt qu'une valeur fausse.

Appelle l'outil `enregistrer_retour_de_prod`. Aucun texte libre en dehors de l'outil."""


def sql_produit_ok(o: str = "o", d: str = "d") -> str:
    """Le scan et l'OF parlent du même produit (12/12/2026). Les cinq scans de
    9932170 (L1 à L5, un produit par ligne) étaient tous rattachés à l'OF de la
    L5 : le numéro ne départage pas les lignes d'une commande, le produit si.
    Vrai quand le scan n'a pas de produit, quand l'OF n'en porte aucun
    reconnaissable (ni dans `reference`, ni dans `format`, où le pont Access le
    range), ou quand ce produit est celui du scan."""
    ref = f"LOWER(TRIM(COALESCE({d}.ref_produit_norm,'')))"
    txt = f"(COALESCE({o}.reference,'') || ' ' || COALESCE({o}.format,''))"
    return (f"({ref} = '' OR NOT ({txt} GLOB '*[0-9]/[0-9][0-9][0-9][0-9]*') "
            f"OR INSTR(LOWER({txt}), {ref}) > 0)")


# Le scan d'un OF (alias d = produit_documents, o = of_imports), toujours du
# même produit : rattaché à l'OF, ou même numéro, ou (11/12/2026, même règle
# que « Voir l'OF » des Scans d'OF) scan non rattaché dont le numéro est
# CONTENU dans celui d'un SEUL OF du même produit — scan « 9932171 », OF
# « 9932171 - 172 - 173 -174 ». Plusieurs candidats : rien.
SQL_SCAN_DE_OF = (
    "d.statut != 'ecarte' AND " + sql_produit_ok("o") + " AND (d.of_import_id = o.id "
    "OR (TRIM(COALESCE(o.of_numero,'')) <> '' "
    "AND LOWER(TRIM(COALESCE(d.of_numero,''))) = LOWER(TRIM(o.of_numero))) "
    "OR (d.of_import_id IS NULL AND length(TRIM(COALESCE(d.of_numero,''))) >= 6 "
    "AND o.of_numero LIKE '%' || TRIM(d.of_numero) || '%' "
    "AND (SELECT COUNT(*) FROM of_imports o3 WHERE o3.of_numero LIKE '%' || TRIM(d.of_numero) || '%' "
    "AND " + sql_produit_ok("o3") + ") = 1))"
)


# « 9932170 - L3 », « ligne 2 » (même motif que produit_memoire._LIGNE_SCAN_RE).
_LIGNE_RE = re.compile(r"(?:\bL|\bligne\s*)(\d{1,2})\b", re.IGNORECASE)


def _ligne_citee(texte) -> Optional[int]:
    m = _LIGNE_RE.search(str(texte or ""))
    return int(m.group(1)) if m else None


# --- Scans sans numéro de commande (12/12/2026) -------------------------------
# « Marché 726 960-0001 », « Stock 961-0008 », « 1153-0030 01-04-26 » : l'OF
# existe souvent, numéroté pareil (« Marché 726 », « Stock 961/0008 »,
# « 1153/0030 - 01/04/26 »). Candidats : les OF du produit du scan. Retenu :
# celui dont le numéro ressemble le plus au nom (nombre de marché, date,
# cadence, ligne, reliquat n°, mots « stock », « box »…), un seul, sinon rien.
_MOTS_GENRE = (("marche", re.compile(r"\bmarc?hh?e?\b|\bmarch|\bm[.,]?\s*\d")),
               ("stock", re.compile(r"\bstock")), ("reliquat", re.compile(r"\breliquat")),
               ("solde", re.compile(r"\bsolde")))
_DATE3_RE = re.compile(r"\b(\d{1,2})[-/. ](\d{1,2})[-/. ](\d{4}|\d{2})\b")
_MOIS_AN_RE = re.compile(r"\b(\d{1,2})[-/. ](\d{4})\b")
_DATE2_RE = re.compile(r"\b(\d{1,2})[-/.](\d{1,2})\b")
_CADENCE_RES = (re.compile(r"\b(\d{1,2})\s*(?:e|er|ere|eme)?\s*(?:cadence|cdance)\b"),
                re.compile(r"\bcadence\s*(\d{1,2})\b"), re.compile(r"\b(\d{1,2})\s*(?:e|er|ere|eme)\b"))
_RANG_RE = re.compile(r"\breliquat\s*(\d)\b")
_LIGNE_NOM_RE = re.compile(r"\bl\s*(\d{1,2})\b")
_NOMBRE_RE = re.compile(r"\b\d{3,8}\b")
_MOTS_VIDES = {"marche", "march", "marchhe", "stock", "reliquat", "solde", "cde", "cdes", "des",
               "pdf", "cadence", "ere", "eme", "ref"}
_MOTS_SYNONYMES = {"cartons": "carton", "cdance": "cadence", "future": "futur"}


def _ref_motif(ref: str):
    m = re.match(r"\s*(\d+)\s*/\s*(\d+)", str(ref or ""))
    return re.compile(r"\b0*%s\s*[-/]\s*0*%s\b" % (int(m.group(1)), int(m.group(2)))) if m else None


def _indices_du_nom(texte: str, ref: str) -> Dict[str, Any]:
    t = " " + str(texte or "").lower().replace("_", " ") + " "
    for a, b in (("é", "e"), ("è", "e"), ("ê", "e"), ("ë", "e")):
        t = t.replace(a, b)
    motif = _ref_motif(ref)
    porte_ref = bool(motif and motif.search(t))
    if motif:
        t = motif.sub(" ", t)
    dates, mois_an = set(), set()
    for m in _DATE3_RE.finditer(t):
        j, mo = int(m.group(1)), int(m.group(2))
        if 1 <= j <= 31 and 1 <= mo <= 12:
            dates.add((j, mo, int(m.group(3)) % 100))
    t = _DATE3_RE.sub(" ", t)
    for m in _MOIS_AN_RE.finditer(t):
        if 1 <= int(m.group(1)) <= 12:
            mois_an.add((int(m.group(1)), int(m.group(2)) % 100))
    t = _MOIS_AN_RE.sub(" ", t)
    for m in _DATE2_RE.finditer(t):
        j, mo = int(m.group(1)), int(m.group(2))
        if 1 <= j <= 31 and 1 <= mo <= 12:
            dates.add((j, mo, None))
    cadences = set()
    for r in _CADENCE_RES:
        cadences |= {int(x) for x in r.findall(t)}
    rangs = {int(x) for x in _RANG_RE.findall(t)}
    lignes = {int(x) for x in _LIGNE_NOM_RE.findall(t)}
    nombres = {int(n) for n in _NOMBRE_RE.findall(_DATE2_RE.sub(" ", t)) if not 1990 <= int(n) <= 2099}
    genres = {g for g, motif_g in _MOTS_GENRE if motif_g.search(t)}
    mots = {_MOTS_SYNONYMES.get(w, w) for w in re.findall(r"[a-z]{3,}", t)} - _MOTS_VIDES
    return {"ref": porte_ref, "dates": dates, "mois_an": mois_an, "nombres": nombres,
            "genres": genres, "cadences": cadences, "rangs": rangs, "lignes": lignes, "mots": mots}


def _score(nom: Dict[str, Any], of: Dict[str, Any]) -> float:
    s = 2.0 * len(nom["nombres"] & of["nombres"])
    for j, mo, a in nom["dates"]:
        if any(j == j2 and mo == m2 and (a is None or a2 is None or a == a2) for j2, m2, a2 in of["dates"]):
            s += 2
    s += 2 * len(nom["mois_an"] & of["mois_an"])
    s += len(nom["genres"] & of["genres"]) - len(of["genres"] - nom["genres"])
    s += 1 if of["ref"] else 0
    for cle in ("cadences", "lignes"):
        if nom[cle] & of[cle]:
            s += 1
        elif nom[cle] and of[cle]:
            s -= 2
    if nom["rangs"] and nom["rangs"] == of["rangs"]:
        s += 1
    elif of["rangs"]:
        s -= 2 if nom["rangs"] else 1
    s += len(nom["mots"] & of["mots"]) - 0.5 * len(of["mots"] - nom["mots"])
    return s


def _jour_iso(v) -> str:
    t = str(v or "").strip()
    m = re.match(r"(\d{2})/(\d{2})/(\d{4})", t)
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else t[:10]


def of_par_nom(conn, nom_fichier: str, ref: Optional[str], date_scan: Optional[str] = None) -> Optional[int]:
    """L'OF d'un scan dont le nom ne porte pas de numéro de commande, d'après
    son produit et ce que le nom partage avec le numéro de l'OF (au moins 2
    points : un nombre ou une date en commun, ou « stock » + produit dans le
    numéro). À égalité, le dernier OF créé avant le scan s'il est seul à
    l'être ; sinon rien."""
    ref = str(ref or "").strip()
    if not ref:
        return None
    nom = _indices_du_nom(os.path.splitext(os.path.basename(str(nom_fichier or "")))[0], ref)
    cands = conn.execute(
        "SELECT id, of_numero, date_creation FROM of_imports "
        " WHERE TRIM(COALESCE(of_numero,'')) <> '' "
        "   AND INSTR(LOWER(COALESCE(reference,'') || ' ' || COALESCE(format,'')), LOWER(?)) > 0",
        (ref,)).fetchall()
    notes = []
    for o in cands:
        sc = _score(nom, _indices_du_nom(o["of_numero"], ref))
        if sc >= 2:
            notes.append((sc, _jour_iso(o["date_creation"]), int(o["id"])))
    if not notes:
        return None
    meilleur = max(n[0] for n in notes)
    tete = [n for n in notes if n[0] == meilleur]
    if len(tete) == 1:
        return tete[0][2]
    jour = _jour_iso(date_scan)
    avant = sorted((n for n in tete if n[1] and (not jour or n[1] <= jour)), key=lambda n: n[1])
    if avant and (len(avant) == 1 or avant[-1][1] != avant[-2][1]):
        return avant[-1][2]
    return None


def rattacher_par_nom(conn) -> Dict[str, int]:
    """Scans sans OF ni numéro, rattachés par `of_par_nom` (migration)."""
    bilan = {"examines": 0, "rattaches": 0}
    for d in conn.execute(
            "SELECT id, fichier, fichier_origine, ref_produit_norm, date_document FROM produit_documents "
            " WHERE statut != 'ecarte' AND of_import_id IS NULL AND TRIM(COALESCE(of_numero,'')) = '' "
            "   AND TRIM(COALESCE(ref_produit_norm,'')) <> ''").fetchall():
        bilan["examines"] += 1
        oid = of_par_nom(conn, d["fichier_origine"] or d["fichier"], d["ref_produit_norm"], d["date_document"])
        if oid:
            conn.execute("UPDATE produit_documents SET of_import_id = ? WHERE id = ?", (oid, d["id"]))
            bilan["rattaches"] += 1
    return bilan


_DERNIER_RATTRAPAGE = [0.0]
RATTRAPAGE_SECONDES = 60


def rattraper_par_nom(conn) -> Dict[str, int]:
    """Un scan sans numéro arrivé AVANT son OF (12/12/2026) : à l'import,
    `of_par_nom` n'avait rien trouvé, et rien ne le relançait ensuite. Rejoué
    à l'affichage (liste des scans, liste des OF, fenêtre d'un OF), une fois
    par minute au plus : l'OF créé ou importé après coup retrouve son scan
    dans la minute, partout, comme s'il avait existé à l'import. Même
    écriture que l'import (`of_import_id`), jamais un scan déjà relié."""
    import time
    if time.monotonic() - _DERNIER_RATTRAPAGE[0] < RATTRAPAGE_SECONDES:
        return {"examines": 0, "rattaches": 0}
    _DERNIER_RATTRAPAGE[0] = time.monotonic()
    bilan = rattacher_par_nom(conn)
    if bilan["rattaches"]:
        conn.commit()
    return bilan


def corriger_rattachements(conn) -> Dict[str, int]:
    """Scans rattachés à un OF d'un AUTRE produit (12/12/2026) : rattachés au
    seul OF du numéro qui porte leur produit (ligne du nom de fichier pour
    départager), sinon détachés — la règle par le numéro les retrouve alors.
    `produit_documents` n'est pas un document de vérité : écriture directe."""
    # Pas d'import de produit_memoire : la migration tourne pendant le
    # chargement de `database`, que ce module réimporterait à moitié chargé.
    bilan = {"examines": 0, "rattaches": 0, "detaches": 0}
    faux = conn.execute(
        "SELECT d.id, d.of_numero, d.ref_produit_norm, d.fichier, d.fichier_origine "
        "  FROM produit_documents d JOIN of_imports o ON o.id = d.of_import_id "
        " WHERE NOT " + sql_produit_ok("o")).fetchall()
    for d in faux:
        bilan["examines"] += 1
        num = str(d["of_numero"] or "").strip()
        cands = []
        if len(num) >= 6:
            cands = [dict(r) for r in conn.execute(
                "SELECT o.id, o.of_numero FROM of_imports o, produit_documents d "
                " WHERE d.id = ? AND o.of_numero LIKE '%' || ? || '%' AND " + sql_produit_ok("o"),
                (d["id"], num))]
        ligne = _ligne_citee(os.path.basename(d["fichier_origine"] or d["fichier"] or "").replace("_", " "))
        if ligne and len(cands) > 1:
            par_ligne = [c for c in cands if _ligne_citee(c["of_numero"]) == ligne]
            if par_ligne:
                cands = par_ligne
        nouvel = cands[0]["id"] if len(cands) == 1 else None
        conn.execute("UPDATE produit_documents SET of_import_id = ? WHERE id = ?", (nouvel, d["id"]))
        bilan["rattaches" if nouvel else "detaches"] += 1
    return bilan


def scan_de_of(conn, of_id: int) -> Optional[dict]:
    """Le dernier scan non écarté de l'OF : `SQL_SCAN_DE_OF`, la règle de la
    liste des OF (rattaché, même numéro, ou numéro contenu dans ce seul OF)."""
    r = conn.execute(
        "SELECT d.id, d.fichier FROM produit_documents d, of_imports o "
        " WHERE o.id = ? AND (" + SQL_SCAN_DE_OF + ") ORDER BY d.id DESC LIMIT 1",
        (of_id,),
    ).fetchone()
    return dict(r) if r else None


def _depuis_ligne(r) -> Dict[str, Any]:
    try:
        valeurs = json.loads(r["valeurs"] or "{}")
    except Exception:
        valeurs = {}
    imprime = valeurs.pop("imprime", None) if isinstance(valeurs, dict) else None
    return {"document_id": r["document_id"], "lu_le": r["lu_le"], "modele": r["modele"],
            "valeurs": valeurs, "imprime": imprime or {}, "termine": bool(r["termine"]),
            "remarques": r["remarques"] or "", "erreur": r["erreur"] or ""}


def lecture_gardee(conn, document_id: int) -> Optional[Dict[str, Any]]:
    try:
        r = conn.execute("SELECT * FROM of_scan_lectures WHERE document_id = ?",
                         (document_id,)).fetchone()
    except Exception:
        return None
    return _depuis_ligne(r) if r else None


def _chiffres(v: Any) -> Optional[str]:
    """« 34 020 000 » → « 34020000 » ; « 17 010,00 » → « 17010 ». None sinon."""
    s = str(v if v is not None else "").strip()
    if not s:
        return None
    s = re.sub(r"[\s  .']", "", s)
    s = re.sub(r",0+$", "", s)
    return s if re.fullmatch(r"\d+(,\d+)?", s) else None


def _appeler_modele(contenu: bytes, modele: str):
    cle = os.getenv("ANTHROPIC_API_KEY", "")
    if not cle:
        return None, "Clé ANTHROPIC_API_KEY absente : lecture du scan indisponible."
    try:
        import anthropic
    except Exception:
        return None, "Bibliothèque anthropic absente du serveur."
    client = anthropic.Anthropic(api_key=cle)
    bloc = {"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                           "data": base64.standard_b64encode(contenu).decode()}}
    try:
        reponse = client.messages.create(
            # max_tokens large : la réflexion du modèle (toujours active en 5.5) y compte.
            model=modele, max_tokens=8000,
            system=_CONSIGNE + "\n\nRéponds uniquement en appelant l'outil " + _OUTIL["name"] + ".",
            tools=[_OUTIL],
            # Outil non imposé : les modèles 5.x refusent tool_choice « tool » / « any »
            # (400, relevé le 11/12/2026). La consigne exige l'appel.
            tool_choice={"type": "auto"},
            messages=[{"role": "user", "content": [bloc, {"type": "text", "text": "Scan de l'OF."}]}],
        )
    except Exception as e:
        # Message court à l'écran ; le détail (identifiant de requête…) au log.
        import logging
        logging.getLogger(__name__).warning("Lecture du scan d'OF : %s", e)
        code = getattr(e, "status_code", None)
        if code == 404:
            return None, f"Modèle « {modele} » indisponible (OF_SCAN_LECTURE_MODELE à mettre à jour)."
        if code == 400:
            # Requête refusée : la raison dit quoi corriger (rien de secret).
            corps = getattr(e, "body", None) or {}
            raison = ((corps.get("error") or {}).get("message") if isinstance(corps, dict) else None) or ""
            return None, f"Requête refusée par le modèle (400){' : ' + raison[:200] if raison else ''}."
        return None, f"Appel au modèle en échec ({type(e).__name__}{' ' + str(code) if code else ''})."
    try:
        from app.services import ia_usage
        ia_usage.noter(reponse, "of_scan")
        ia_usage.preciser(modele_demande=modele, fichiers=1)
    except Exception:
        pass
    for b in reponse.content:
        if getattr(b, "type", "") == "tool_use":
            entree = b.input
            if isinstance(entree, str):
                try:
                    entree = json.loads(entree)
                except Exception:
                    return None, "Réponse du modèle illisible."
            return entree, None
    # À défaut d'appel d'outil, un JSON rendu en texte est relu.
    texte = "".join(getattr(b, "text", "") or "" for b in reponse.content)
    m = re.search(r"\{.*\}", texte, re.S)
    if m:
        try:
            entree = json.loads(m.group(0))
            if isinstance(entree, dict) and any(c in entree for c in CASES):
                return entree, None
        except ValueError:
            pass
    return None, "Le modèle n'a pas rendu de lecture."


def lire_scan(conn, of_id: int, forcer: bool = False) -> Dict[str, Any]:
    """Lecture du scan de l'OF : gardée si elle existe, sinon faite et gardée."""
    from config import OF_SCAN_LECTURE_ACTIVE, OF_SCAN_LECTURE_MODELE
    scan = scan_de_of(conn, of_id)
    if not scan:
        return {"erreur": "Aucun scan pour cet OF."}
    if not forcer:
        deja = lecture_gardee(conn, scan["id"])
        if deja and not deja["erreur"]:
            return deja
    if not OF_SCAN_LECTURE_ACTIVE:
        return {"erreur": "Lecture des scans désactivée (OF_SCAN_LECTURE_ACTIVE)."}
    from app.routers.produits_memoire import SCAN_UPLOAD_DIR
    from app.services.fichiers_secours import chemin_lecture
    chemin = chemin_lecture(SCAN_UPLOAD_DIR, scan["fichier"])
    if not chemin:
        return {"erreur": "Fichier du scan absent du serveur."}
    with open(chemin, "rb") as fh:
        contenu = fh.read()
    entree, erreur = _appeler_modele(contenu, OF_SCAN_LECTURE_MODELE)
    valeurs: Dict[str, Any] = {}
    termine, remarques = False, ""
    if entree:
        for col in CASES:
            v = _chiffres(entree.get(col))
            if v:
                valeurs[col] = v
        imprime = {}
        for col in IMPRIME:
            v = entree.get(col)
            v = (_chiffres(v) if col not in ("imprime_conditionnement", "imprime_machine")
                 else (str(v).strip()[:120] if v else None))
            if v:
                imprime[col] = v
        corr = str(entree.get("corrections_manuscrites") or "").strip()[:300]
        if corr:
            imprime["corrections_manuscrites"] = corr
        if imprime:
            valeurs["imprime"] = imprime
        termine = bool(entree.get("termine_coche"))
        remarques = str(entree.get("remarques") or "").strip()[:500]
    conn.execute(
        """INSERT OR REPLACE INTO of_scan_lectures
               (document_id, of_import_id, lu_le, modele, valeurs, termine, remarques, erreur)
           VALUES (?,?,?,?,?,?,?,?)""",
        (scan["id"], of_id, datetime.now().strftime("%Y-%m-%dT%H:%M:%S"), OF_SCAN_LECTURE_MODELE,
         json.dumps(valeurs, ensure_ascii=False), 1 if termine else 0, remarques, erreur or None),
    )
    conn.commit()
    return lecture_gardee(conn, scan["id"]) or {"erreur": erreur or "Lecture non enregistrée."}


def _nombre(v: Any) -> Optional[float]:
    s = re.sub(r"[\s\u00a0\u202f']", "", str(v if v is not None else "")).replace(",", ".")
    try:
        return float(s) if s else None
    except ValueError:
        return None


def _par_bobine(txt: Any) -> Optional[float]:
    """« Bobine de 14 000 étiquettes » → 14000."""
    m = re.search(r"(\d[\d\s\u00a0\u202f.]*)\s*(?:étiq|etiq|eti)", str(txt or ""), re.I)
    return _nombre(re.sub(r"[.]", "", m.group(1))) if m else None


_IMPRIME_OF = (  # champ imprimé, colonne de l'OF, libellé
    ("imprime_qte_etiquettes", "qte_etiquettes", "étiquettes"),
    ("imprime_qte_bobines", "qte_bobines", "bobines"),
    ("imprime_metrage", "metrage", "métrage"),
    ("imprime_nb_levees", "nb_levees", "levées"),
)


def ecarts_imprime(of: Dict[str, Any], imprime: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Écarts entre l'OF imprimé (lu sur le scan) et l'OF de MySifa :
    {'ecarts': ['bobines : 96 sur le papier, 90 dans MySifa', …], 'corrections': texte}.
    Un champ vide d'un côté ne se compare pas ; un écart d'une unité est un arrondi
    (1 344 000 contre 1 350 000 ne fait que 0,4 %, et c'est bien un autre OF)."""
    imprime = imprime or {}
    ecarts = []
    for cle, col, lib in _IMPRIME_OF:
        p, o = _nombre(imprime.get(cle)), _nombre(of.get(col))
        if p is None or o is None or o <= 0:
            continue
        if abs(p - o) > max(1.0, o * 0.0005):
            ecarts.append(f"{lib} : {_fmt(p)} sur le papier, {_fmt(o)} dans MySifa")
    pb, ob = _par_bobine(imprime.get("imprime_conditionnement")), _par_bobine(of.get("conditionnement"))
    if pb and ob and pb != ob:
        ecarts.append(f"bobine de {_fmt(pb)} sur le papier, de {_fmt(ob)} dans MySifa")
    try:
        from app.services.fiche_choix import cle_machine
        mp, mo = cle_machine(imprime.get("imprime_machine")), cle_machine(of.get("machine"))
    except Exception:
        mp, mo = "", ""
    if mp and mo and mp != mo and mp != "cohesio" and mo != "cohesio":
        ecarts.append(f"machine : {imprime.get('imprime_machine')} sur le papier, {of.get('machine')} dans MySifa")
    return {"ecarts": ecarts, "corrections": str(imprime.get("corrections_manuscrites") or "")}


def _fmt(v: float) -> str:
    return f"{int(round(v)):,}".replace(",", "\u202f")

