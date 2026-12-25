"""
Devis : une quantité différente de celle du nom de fichier ne demande plus de
relecture.

145 devis étaient « à vérifier » le 25/12/2026, dont 143 pour ce seul motif.
Or la fiche de rentabilité ramène déjà le devis à la quantité produite : il n'y
a rien à corriger. La migration du 20/11/2026 (`devis_quantite_multiple_coherente`)
n'avait repris que les notes en forme courte ; les premiers imports portaient la
forme longue, et sont restés signalés même pour un multiple exact.

Ce qui change :
- la remarque de quantité quitte la note, et le drapeau tombe quand c'était sa
  seule raison. Les autres raisons (champ non lu, incohérence) restent ;
- dans `coherence_json`, elle disparaît quand l'écart est négligeable ou exact,
  et devient une simple information sinon.
"""
import json
import re

NOM = "devis_alertes_quantite_info"
DEPEND = ["devis_quantite_multiple_coherente"]

_N = r"([\d\s\u00a0\u202f]+)"
_COURT = re.compile(r"Fichier : " + _N + r" ex · calculs : " + _N + r" ex")
_LONG = re.compile(r"Le nom du fichier annonce " + _N + r" ex, qui est bien un palier du devis"
                   r" — mais les temps sont calculés pour " + _N + r" ex\."
                   r"(?: Comparer la production réelle à ces temps fausserait l'écart\.)?")


def _nombre(txt):
    return float(re.sub(r"\D", "", txt) or 0)


def _coherentes(a, b):
    if a <= 0 or b <= 0:
        return False
    grand, petit = max(a, b), min(a, b)
    return abs(grand - round(grand / petit) * petit) < 1 or (grand - petit) / grand <= 0.10


def _alleger(coherence):
    out = []
    for c in coherence:
        if not isinstance(c, dict):
            out.append(c)
            continue
        m = _LONG.search(str(c.get("message") or ""))
        if not m:
            out.append(c)
            continue
        fichier, calculs = _nombre(m.group(1)), _nombre(m.group(2))
        if _coherentes(fichier, calculs):
            continue
        out.append({**c, "niveau": "info", "message":
                    f"Le nom du fichier annonce {m.group(1).strip()} ex, les temps sont calculés pour "
                    f"{m.group(2).strip()} ex. La fiche de rentabilité ramène le devis à la quantité du dossier."})
    return out


def appliquer(conn):
    cols = {r[1] for r in conn.execute("PRAGMA table_info(devis)").fetchall()}
    if not {"a_verifier", "note", "coherence_json"} <= cols:
        return
    repris = leves = 0
    for did, note, brut, flag in conn.execute(
        "SELECT id, note, coherence_json, a_verifier FROM devis "
        "WHERE note LIKE '%calculs : %' OR note LIKE '%Le nom du fichier annonce %' "
        "   OR coherence_json LIKE '%Le nom du fichier annonce %'"
    ).fetchall():
        note = note or ""
        reste = _LONG.sub("", _COURT.sub("", note))
        reste = " · ".join(p.strip() for p in reste.split(" · ") if p.strip())
        try:
            liste = json.loads(brut or "[]")
            coherence = json.dumps(_alleger(liste), ensure_ascii=False) if isinstance(liste, list) else brut
        except (TypeError, ValueError):
            coherence = brut
        # Le drapeau ne tombe que si la note disait la quantité et rien d'autre.
        nouveau = 0 if (note and not reste) else flag
        leves += bool(flag) and not nouveau
        repris += 1
        conn.execute("UPDATE devis SET note=?, a_verifier=?, coherence_json=? WHERE id=?",
                     (reste, nouveau, coherence, did))
    conn.commit()
    print(f"[MySifa] migration {NOM} : {repris} devis repris, {leves} ne sont plus à vérifier.")
