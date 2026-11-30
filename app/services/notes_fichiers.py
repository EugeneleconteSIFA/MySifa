"""MySifa — Mes notes : documents joints et conversion d'un tableur en tableau.

Un document joint (bloc « fichier ») est contrôlé à l'envoi : extension admise
ET signature binaire cohérente. Aucun format exécutable ni scriptable (pas de
HTML, SVG, XLSM, exécutable) : le contenu est servi en téléchargement, seul le
PDF a un aperçu dans la page.

`lire_grille` transforme un CSV ou un classeur Excel en lignes de cellules
(texte brut) pour un bloc « tableau », dans les limites de l'éditeur.
"""
from __future__ import annotations

import csv
import datetime as dt
import io

from app.services.notes import TAB_COLONNES_MAX, TAB_LIGNES_MAX

FICHIER_MAX_MO = 25

_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_ZIP = b"PK\x03\x04"

# extension → (type MIME servi, famille de signature)
FORMATS = {
    "pdf": ("application/pdf", "pdf"),
    "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", "zip"),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "zip"),
    "pptx": ("application/vnd.openxmlformats-officedocument.presentationml.presentation", "zip"),
    "odt": ("application/vnd.oasis.opendocument.text", "zip"),
    "ods": ("application/vnd.oasis.opendocument.spreadsheet", "zip"),
    "odp": ("application/vnd.oasis.opendocument.presentation", "zip"),
    "zip": ("application/zip", "zip"),
    "doc": ("application/msword", "ole"),
    "xls": ("application/vnd.ms-excel", "ole"),
    "ppt": ("application/vnd.ms-powerpoint", "ole"),
    "msg": ("application/vnd.ms-outlook", "ole"),
    "csv": ("text/csv; charset=utf-8", "texte"),
    "txt": ("text/plain; charset=utf-8", "texte"),
    "rtf": ("application/rtf", "rtf"),
}
TABLEURS = ("csv", "xlsx")


def extension(nom: str) -> str:
    nom = (nom or "").strip().lower()
    return nom.rsplit(".", 1)[-1] if "." in nom else ""


def controler(nom: str, brut: bytes) -> tuple[str, str]:
    """(ext, mime) d'un document admis, sinon ValueError avec un message actionnable."""
    ext = extension(nom)
    if ext not in FORMATS:
        raise ValueError("Format non pris en charge — PDF, Word, Excel, PowerPoint, OpenDocument, CSV, texte, RTF, ZIP ou Outlook.")
    if not brut:
        raise ValueError("Fichier vide.")
    mime, famille = FORMATS[ext]
    ok = {
        "pdf": brut.startswith(b"%PDF-"),
        "zip": brut.startswith(_ZIP),
        "ole": brut.startswith(_OLE),
        "rtf": brut.startswith(b"{\\rtf"),
        "texte": b"\x00" not in brut[:65536],
    }[famille]
    if not ok:
        raise ValueError(f"Le contenu ne correspond pas à un fichier .{ext}.")
    return ext, mime


def _texte_csv(brut: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return brut.decode(enc)
        except UnicodeDecodeError:
            continue
    return brut.decode("utf-8", "replace")


def _cellule(v) -> str:
    """Valeur de tableur → texte affiché à la française."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "Oui" if v else "Non"
    if isinstance(v, dt.datetime):
        return v.strftime("%d/%m/%Y %H:%M") if (v.hour or v.minute) else v.strftime("%d/%m/%Y")
    if isinstance(v, dt.date):
        return v.strftime("%d/%m/%Y")
    if isinstance(v, float):
        if v.is_integer():
            return str(int(v))
        return f"{v:.6f}".rstrip("0").rstrip(".").replace(".", ",")
    return " ".join(str(v).split("\n")).strip()


def lire_grille(brut: bytes, ext: str) -> dict:
    """{"lignes": [[str]], "tronque": bool} depuis un CSV ou un XLSX (première feuille)."""
    lignes: list[list[str]] = []
    if ext == "csv":
        texte = _texte_csv(brut)
        try:
            dialecte = csv.Sniffer().sniff(texte[:4096], delimiters=";,\t|")
        except csv.Error:
            dialecte = csv.excel
            dialecte.delimiter = ";" if texte[:4096].count(";") >= texte[:4096].count(",") else ","
        for ligne in csv.reader(io.StringIO(texte), dialecte):
            lignes.append([c.strip() for c in ligne])
            if len(lignes) > TAB_LIGNES_MAX:
                break
    elif ext == "xlsx":
        from openpyxl import load_workbook
        try:
            wb = load_workbook(io.BytesIO(brut), read_only=True, data_only=True)
        except Exception as exc:  # classeur corrompu ou protégé
            raise ValueError("Classeur illisible — enregistrez-le au format .xlsx ou .csv.") from exc
        ws = wb.worksheets[0]
        for row in ws.iter_rows(values_only=True):
            lignes.append([_cellule(v) for v in row])
            if len(lignes) > TAB_LIGNES_MAX:
                break
        wb.close()
    else:
        raise ValueError("Seuls un CSV et un classeur .xlsx se convertissent en tableau.")
    # Lignes et colonnes vides en fin de grille : retirées.
    while lignes and not any(lignes[-1]):
        lignes.pop()
    if not lignes:
        raise ValueError("Aucune donnée dans ce fichier.")
    largeur = max((max((k + 1 for k, c in enumerate(l) if c), default=0) for l in lignes), default=0)
    tronque = len(lignes) > TAB_LIGNES_MAX or largeur > TAB_COLONNES_MAX
    largeur = max(1, min(TAB_COLONNES_MAX, largeur))
    lignes = [(l + [""] * largeur)[:largeur] for l in lignes[:TAB_LIGNES_MAX]]
    return {"lignes": lignes, "tronque": tronque}
