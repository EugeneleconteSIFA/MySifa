"""Reprise des nombres à milliers mal lus à l'import des PDF d'OF (11/12/2026).

Le motif `[\\d,\\.]+` de `parse_of_pdf` s'arrêtait à l'espace des milliers :
« Quantité bobines 3 080,00 » donnait 3, « Qté totale 1 368,3 kg » ne se lisait pas du tout (le « kg » ne suivait
pas le premier groupe) : la colonne est restée vide, sans valeur à réparer.
Le motif est corrigé dans `of_import._PATTERNS` ; ce module répare les OF déjà
importés en relisant leur PDF.

On ne corrige un champ que si sa valeur actuelle est EXACTEMENT ce que
l'ancien motif lisait dans ce PDF : une valeur corrigée depuis (ADV, Access,
réimport) n'est jamais touchée. L'écriture passe par `documents_verite`.
"""
from __future__ import annotations

import os
import re
from io import BytesIO

_ANCIEN = r"([\d,\.]+)"
_NOMBRE = r"(\d{1,3}(?:[   ]\d{3})+(?:[,\.]\d+)?|[\d,\.]+)"
_CHAMPS = {
    "qte_bobines": (r"Quantit[eé] bobines\s+", ""),
}


def _nombre(txt):
    if txt is None:
        return None
    s = re.sub(r"[   ]", "", txt.strip()).replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def corrections_du_texte(texte: str, actuel: dict) -> dict:
    """Champs à corriger : l'ancien motif donne la valeur actuelle, le nouveau
    en donne une autre."""
    out = {}
    for champ, (avant, apres) in _CHAMPS.items():
        a = re.search(avant + _ANCIEN + apres, texte, re.IGNORECASE | re.MULTILINE)
        n = re.search(avant + _NOMBRE + apres, texte, re.IGNORECASE | re.MULTILINE)
        if not a or not n:
            continue
        va, vn = _nombre(a.group(1)), _nombre(n.group(1))
        cur = actuel.get(champ)
        if va is None or vn is None or cur is None or vn == va:
            continue
        if abs(float(cur) - va) < 1e-9:
            out[champ] = vn
    return out


def candidats(conn):
    return conn.execute(
        """SELECT id, pdf_filename, qte_bobines, qte_adhesif_kg FROM of_imports
           WHERE COALESCE(pdf_filename,'') <> ''
             AND qte_bobines > 0 AND qte_bobines < 1000
             AND COALESCE(qte_etiquettes,0) / qte_bobines > 5000"""
    ).fetchall()


def reprendre(conn) -> dict:
    import pdfplumber
    from config import UPLOAD_DIR
    from app.services.documents_verite import appliquer_maj
    from app.services.fichiers_secours import chemin_lecture

    dossier = os.path.join(UPLOAD_DIR, "of")
    bilan = {"lus": 0, "corriges": [], "sans_pdf": 0, "erreurs": 0}
    for r in candidats(conn):
        chemin = chemin_lecture(dossier, r["pdf_filename"])
        if not chemin:
            bilan["sans_pdf"] += 1
            continue
        try:
            with open(chemin, "rb") as f, pdfplumber.open(BytesIO(f.read())) as pdf:
                texte = "\n".join((p.extract_text() or "") for p in pdf.pages)
            bilan["lus"] += 1
            maj = corrections_du_texte(texte, dict(r))
            if maj:
                appliquer_maj(conn, "of_imports", r["id"], maj, origine="import_pdf",
                              auteur="relecture du PDF", proteger_manuels=False)
                # Commit par OF : la reprise tourne en fond pendant que
                # l'application sert, elle ne garde pas le verrou d'écriture
                # pendant la lecture du PDF suivant.
                conn.commit()
                bilan["corriges"].append((r["id"], maj))
        except Exception:
            bilan["erreurs"] += 1
    return bilan
