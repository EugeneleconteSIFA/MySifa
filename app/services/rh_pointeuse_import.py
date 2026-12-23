"""
Lecture d'un export de la pointeuse (PDF, CSV ou Excel).

PDF : l'édition « Pointages origine + retenu, date à date » du logiciel de
pointage, voir `_lire_pdf`.

CSV et Excel : le lecteur reconnaît les colonnes par leur titre : badge (ou matricule), nom,
date, et une ou plusieurs colonnes d'heures. Une ligne par pointage ou une ligne
par jour, les deux conviennent ; une cellule peut contenir plusieurs heures.
Les colonnes de durée ou de total du logiciel sont ignorées : MySifa recalcule.
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List, Optional

_HEURE = re.compile(r"(?<![\d:/])([01]?\d|2[0-3])\s?[:hH]\s?([0-5]\d)(?::[0-5]\d)?(?!\d)")

_TITRES = {
    "badge": ("badge", "matricule", "n badge", "no badge", "numero badge", "numero", "code salarie", "n salarie", "code"),
    "nom": ("nom", "salarie", "employe", "nom prenom", "nom et prenom", "nom salarie"),
    "prenom": ("prenom",),
    "date": ("date", "jour", "date pointage", "date du pointage"),
    "horodatage": ("horodatage", "date heure", "date et heure", "date/heure"),
}
_MOTS_HEURE = ("heure", "pointage", "entree", "sortie", "arrivee", "depart", "debut", "fin", "badgeage")
_MOTS_EXCLUS = ("total", "duree", "nb", "nombre", "retenu", "theorique", "sup", "nuit", "date")


class FichierIllisible(ValueError):
    """Message affichable tel quel à l'utilisateur."""


def normaliser(txt: Any) -> str:
    s = unicodedata.normalize("NFKD", str(txt or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9/]+", " ", s).strip()


def _date(v: Any) -> Optional[date]:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v or "")
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        a, mo, j = (int(x) for x in m.groups())
    else:
        m = re.search(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}|\d{2})(?!\d)", s)
        if not m:
            return None
        j, mo, a = (int(x) for x in m.groups())
        a += 2000 if a < 100 else 0
    try:
        return date(a, mo, j)
    except ValueError:
        return None


def _heures(v: Any) -> List[int]:
    if v is None or v == "":
        return []
    if isinstance(v, (datetime, time)):
        return [v.hour * 60 + v.minute]
    if isinstance(v, timedelta):
        return [int(v.total_seconds() // 60) % 1440]
    if isinstance(v, float) and 0 < v < 1:      # heure Excel : fraction de jour
        return [round(v * 1440) % 1440]
    return [int(h) * 60 + int(m) for h, m in _HEURE.findall(str(v))]


def _lignes(nom_fichier: str, contenu: bytes) -> List[List[Any]]:
    ext = nom_fichier.lower().rsplit(".", 1)[-1]
    if ext in ("xlsx", "xlsm"):
        from openpyxl import load_workbook
        try:
            wb = load_workbook(io.BytesIO(contenu), read_only=True, data_only=True)
        except Exception:
            raise FichierIllisible("Fichier Excel illisible — le réenregistrer au format .xlsx.")
        return [list(l) for ws in wb.worksheets for l in ws.iter_rows(values_only=True)]
    if ext in ("csv", "txt"):
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                txt = contenu.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        tete = txt[:4000]
        sep = max((";", "\t", ",", "|"), key=tete.count)
        return [l for l in csv.reader(io.StringIO(txt), delimiter=sep)]
    raise FichierIllisible("Format non pris en charge — fournir un fichier .pdf, .csv ou .xlsx.")


def _entete(ligne: List[Any]) -> Optional[Dict[str, Any]]:
    cols: Dict[str, Any] = {"heures": []}
    for i, brut in enumerate(ligne):
        t = normaliser(brut)
        if not t:
            continue
        cle = next((k for k, noms in _TITRES.items() if t in noms), None)
        if cle and cle not in cols:
            cols[cle] = i
        elif not cle and any(t.startswith(m) for m in _MOTS_HEURE) \
                and not any(m in t.split() for m in _MOTS_EXCLUS):
            cols["heures"].append(i)
    a_qui = "badge" in cols or "nom" in cols
    a_quand = "horodatage" in cols or ("date" in cols and cols["heures"])
    return cols if a_qui and a_quand else None


_JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
_SALARIE_PDF = re.compile(r"^(\d+)\s+(\D.*)$")
# Au-delà de cette part de la largeur : totaux du jour et du salarié, non lus.
_PART_POINTAGES = 0.55


def _lignes_pdf(contenu: bytes) -> List[str]:
    import pdfplumber
    lignes = []
    try:
        with pdfplumber.open(io.BytesIO(contenu)) as pdf:
            for page in pdf.pages:
                rangs: Dict[int, List[Any]] = {}
                for m in sorted(page.extract_words(), key=lambda w: w["bottom"]):
                    if m["x0"] > page.width * _PART_POINTAGES:
                        continue
                    cle = next((k for k in rangs if abs(k - m["bottom"]) <= 3), m["bottom"])
                    rangs.setdefault(cle, []).append(m)
                for _, mots in sorted(rangs.items()):
                    lignes.append(" ".join(w["text"] for w in sorted(mots, key=lambda w: w["x0"])))
                page.close()
    except Exception:
        raise FichierIllisible("PDF illisible — refaire l'édition depuis le logiciel de pointage.")
    return lignes


def _lire_pdf(contenu: bytes) -> List[Dict[str, str]]:
    """Deux lignes par jour : « Mardi » (origine, le badge) puis la date (retenu).

    Le retenu peut avoir été corrigé dans le logiciel : il fait foi, sauf s'il a
    un nombre impair de pointages (une coupure ajoutée a fait tomber le départ) ;
    l'origine le complète alors.
    """
    out: Dict[Any, Dict[str, str]] = {}
    badge = nom = ""
    origine: List[int] = []
    for ligne in _lignes_pdf(contenu):
        premier = ligne.split(" ", 1)[0]
        if normaliser(premier) in _JOURS:
            origine = _heures(ligne)
            continue
        jour = _date(premier)
        if jour and badge:
            retenu = _heures(ligne[len(premier):])
            for m in set(retenu) | (set(origine) if len(retenu) % 2 or not retenu else set()):
                h = f"{jour.isoformat()}T{m // 60:02d}:{m % 60:02d}"
                out[(badge, h)] = {"badge": badge, "nom": nom, "horodatage": h}
            origine = []
            continue
        s = _SALARIE_PDF.match(ligne)
        if s:
            badge, nom, origine = s[1], s[2].strip(), []
    if not out:
        raise FichierIllisible(
            "Aucun pointage trouvé dans le PDF — utiliser l'édition « Pointages origine + retenu, date à date ».")
    return [out[k] for k in sorted(out)]


def lire_pointages(nom_fichier: str, contenu: bytes) -> List[Dict[str, str]]:
    """[{badge, nom, horodatage: 'AAAA-MM-JJTHH:MM'}], triés et sans répétition."""
    if contenu[:5] == b"%PDF-":
        return _lire_pdf(contenu)
    lignes = _lignes(nom_fichier, contenu)
    cols, out = None, {}
    badge_courant = nom_courant = ""
    for ligne in lignes:
        if cols is None:
            cols = _entete(ligne)
            continue

        def val(cle):
            i = cols.get(cle)
            return ligne[i] if i is not None and i < len(ligne) else None
        b = val("badge")
        b = str(int(b)) if isinstance(b, float) and b.is_integer() else str(b or "").strip()
        n = " ".join(str(x).strip() for x in (val("nom"), val("prenom")) if x not in (None, ""))
        # Exports groupés : badge et nom écrits une fois, en tête du salarié.
        if b or n:
            badge_courant, nom_courant = b or normaliser(n), n or (nom_courant if b == badge_courant else "")
        if not badge_courant:
            continue
        if "horodatage" in cols:
            v = val("horodatage")
            jour, heures = _date(v), _heures(v)
        else:
            jour = _date(val("date"))
            heures = [m for i in cols["heures"] if i < len(ligne) for m in _heures(ligne[i])]
        if not jour:
            continue
        for m in heures:
            h = f"{jour.isoformat()}T{m // 60:02d}:{m % 60:02d}"
            out[(badge_courant, h)] = {"badge": badge_courant, "nom": nom_courant, "horodatage": h}
    if cols is None:
        raise FichierIllisible(
            "Colonnes non reconnues — le fichier doit avoir une ligne de titres avec badge (ou nom), "
            "date et heure.")
    if not out:
        raise FichierIllisible("Aucun pointage trouvé dans le fichier.")
    return [out[k] for k in sorted(out)]
