"""
Annexes imprimables d'une non-conformité : les pièces jointes à la suite de la fiche.

Chaque pièce devient une ou plusieurs pages, dans l'ordre : pièces de la NC,
puis pièces des étapes de suivi (ordre chronologique des étapes).

- Photo : en grand, une ou deux par page, avec sa légende.
- PDF : ses pages telles quelles (fusion pypdf).
- Email .eml : en-tête (De, À, Cc, Date, Objet) et corps, puis ses propres
  pièces jointes (photos, PDF, Word) imprimées à la suite.
- Email .msg : converti en .eml par `outlook_msg`, puis imprimé comme un .eml
  (en-tête, corps, pièces jointes).
- Word .docx : texte, tableaux et photos collées.
- Texte, CSV, HTML : le texte.
- Autre format : une ligne dans le sommaire « non imprimable ».
"""
from __future__ import annotations

import email
import email.policy
import io
import os
from typing import List, Optional

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from app.services.nc_pdf import (
    ACCENT, FILET, GRIS, H, LARGEUR, MARGE, W, _date, _Styles, _t,
)
from app.services.notes_export import _glyphes
from app.services.qualite_nc_ia import (
    _ext, _images_docx, _mime_reel, _texte_docx, _texte_html, _texte_msg,
)

_EXT_IMAGES = ("jpg", "jpeg", "png", "gif", "bmp", "webp", "tif", "tiff", "heic")
# Logos de signature, pictos réseaux sociaux : en dessous, une image n'est pas imprimée.
IMAGE_MIN_PX = 160
TEXTE_MAX = 60_000          # un fil d'emails de 300 pages ne sert à personne sur papier
PROFONDEUR_MAX = 2


class _Lot:
    """Accumule les segments d'annexe : flux reportlab ou PDF d'origine."""

    def __init__(self, st: _Styles):
        self.st = st
        self.segments: list = []        # ("story", [flowables]) | ("pdf", bytes)
        self.sommaire: list = []        # (numéro, nom, rattachement, imprimé: bool, remarque)
        self.courant: Optional[list] = None
        # Titre posé en tête du flux courant : un PDF qui suit le remplace par
        # une mention en pied de ses propres pages (pas de page de titre seule).
        self.titre_len: Optional[int] = None
        self.etiquette = ""

    def story(self) -> list:
        if self.courant is None:
            self.courant = []
            self.segments.append(("story", self.courant))
        return self.courant

    def pdf(self, data: bytes):
        if self.courant is not None and self.titre_len == len(self.courant) and self.segments \
                and self.segments[-1][1] is self.courant:
            self.segments.pop()
        self.courant = None
        self.segments.append(("pdf", data, self.etiquette))


def _titre_annexe(lot: _Lot, numero: int, nom: str, rattache: str):
    st = lot.st
    t = Table([[Paragraph(_t(f"ANNEXE {numero}"), st.label)],
               [Paragraph(_t(nom), st.valeur)],
               [Paragraph(_t(rattache), st.petit)]], colWidths=[LARGEUR])
    t.setStyle(TableStyle([
        ("LINEBEFORE", (0, 0), (0, -1), 2.5, ACCENT),
        ("LEFTPADDING", (0, 0), (-1, -1), 4 * mm),
        ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
    ]))
    return [t, Spacer(1, 4 * mm)]


def _image_flux(data: bytes, max_l: float, max_h: float) -> Optional[Image]:
    try:
        from PIL import Image as PILImage, ImageOps
        im = PILImage.open(io.BytesIO(data))
        im = ImageOps.exif_transpose(im)
        l, h = im.size
        if max(l, h) < IMAGE_MIN_PX:
            return None
        im.thumbnail((2000, 2000))
        if im.mode not in ("RGB", "L"):
            im = im.convert("RGB")
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=85)
        buf.seek(0)
        l, h = im.size
        ratio = min(max_l / l, max_h / h)
        return Image(buf, width=l * ratio, height=h * ratio)
    except Exception:
        return None


def _paragraphes(texte: str, style) -> list:
    texte = (texte or "").strip()
    if len(texte) > TEXTE_MAX:
        texte = texte[:TEXTE_MAX] + "\n\n[… texte tronqué pour l'impression]"
    out = []
    for bloc in texte.replace("\r\n", "\n").split("\n\n"):
        if bloc.strip():
            out.append(Paragraph(_t(bloc.strip()), style))
            out.append(Spacer(1, 2 * mm))
    return out


def _entete_email(lot: _Lot, champs: list) -> Table:
    st = lot.st
    rangs = [[Paragraph(_t(k).upper(), st.label), Paragraph(_t(v), st.corps)] for k, v in champs if v]
    t = Table(rangs, colWidths=[18 * mm, LARGEUR - 18 * mm])
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
        ("LINEBELOW", (0, -1), (-1, -1), 0.6, FILET),
        ("BOTTOMPADDING", (0, -1), (-1, -1), 3 * mm),
    ]))
    return t


def _ajouter_images(lot: _Lot, images: list):
    """images = [(nom, bytes)] → deux par page au plus, en grand."""
    st = lot.st
    haut = (H - 2 * MARGE - 18 * mm - 40 * mm) / 2
    for nom, data in images:
        img = _image_flux(data, LARGEUR, haut)
        if img is None:
            continue
        lot.story().append(KeepTogether([img, Spacer(1, 1.5 * mm),
                                         Paragraph(_t(nom), st.petit), Spacer(1, 5 * mm)]))


def _lire_pdf(data: bytes) -> bool:
    try:
        from pypdf import PdfReader
        r = PdfReader(io.BytesIO(data))
        if r.is_encrypted:
            try:
                r.decrypt("")
            except Exception:
                return False
        return len(r.pages) > 0
    except Exception:
        return False


def _piece(lot: _Lot, nom: str, data: bytes, mime: str, profondeur: int = 0) -> tuple[bool, str]:
    """Imprime une pièce dans le lot courant (après son titre). Rend (imprimé, remarque)."""
    st = lot.st
    ext = _ext(nom)
    mime = (mime or "").lower()

    if ext == "eml" or mime == "message/rfc822":
        try:
            msg = email.message_from_bytes(data, policy=email.policy.default)
        except Exception:
            return False, "email illisible"
        texte = ""
        for genre in ("plain", "html"):
            corps = msg.get_body(preferencelist=(genre,))
            if corps is None:
                continue
            try:
                t = corps.get_content()
            except Exception:
                continue
            if genre == "html":
                t = _texte_html(t)
            if len(t.strip()) > len(texte.strip()):
                texte = t
        s = lot.story()
        s.append(_entete_email(lot, [("De", msg.get("From", "")), ("À", msg.get("To", "")),
                                     ("Cc", msg.get("Cc", "")), ("Date", msg.get("Date", "")),
                                     ("Objet", msg.get("Subject", ""))]))
        s.append(Spacer(1, 3 * mm))
        s += _paragraphes(texte, st.corps) or [Paragraph("Email sans texte.", st.vide)]
        if profondeur < PROFONDEUR_MAX:
            pjs = []
            for pj in msg.iter_attachments():
                try:
                    contenu = pj.get_content()
                except Exception:
                    continue
                if isinstance(contenu, str):
                    contenu = contenu.encode("utf-8", "ignore")
                if isinstance(contenu, email.message.Message):
                    contenu = contenu.as_bytes()
                pjs.append((pj.get_filename() or "piece_jointe", contenu, pj.get_content_type()))
            images = [(n, c) for n, c, m in pjs if _ext(n) in _EXT_IMAGES or m.startswith("image/")]
            autres = [p for p in pjs if (p[0], p[1]) not in images]
            images = [(n, c) for n, c in images if _image_flux(c, 10, 10) is not None]
            noms = [n for n, _ in images] + [n for n, _, _ in autres]
            if noms:
                lot.story().append(Spacer(1, 2 * mm))
                lot.story().append(Paragraph(_t("Pièces jointes de l'email : " + ", ".join(noms)), st.petit))
            if images:
                lot.story().append(PageBreak())
                _ajouter_images(lot, images)
            for n, c, m in autres:
                lot.courant = None
                lot.story().extend(_titre_sous(lot, n, nom))
                lot.titre_len, lot.etiquette = len(lot.story()), f"{lot.etiquette} › {n}"
                ok, rq = _piece(lot, n, c, m, profondeur + 1)
                if not ok:
                    lot.story().append(Paragraph(_t(f"Non imprimable : {rq}."), st.vide))
        return True, ""

    if ext == "msg":
        # Converti en .eml : même rendu qu'un email standard, pièces jointes comprises.
        from app.services.outlook_msg import msg_vers_eml
        eml = msg_vers_eml(data)
        if eml:
            return _piece(lot, (nom.rsplit(".", 1)[0] if "." in nom else nom) + ".eml",
                          eml, "message/rfc822", profondeur)
        t = _texte_msg(data)
        if not t:
            return False, "email Outlook illisible, enregistrez-le en .eml"
        lot.story().extend(_paragraphes(t, st.corps))
        return True, "email Outlook imprimé en texte brut"

    if ext == "pdf" or mime == "application/pdf" or data[:5] == b"%PDF-":
        if not _lire_pdf(data):
            return False, "PDF protégé ou illisible"
        lot.pdf(data)
        return True, ""

    if ext in _EXT_IMAGES or mime.startswith("image/") or _mime_reel(data):
        img = _image_flux(data, LARGEUR, H - 2 * MARGE - 18 * mm - 30 * mm)
        if img is None:
            return False, "image illisible"
        lot.story().append(img)
        return True, ""

    if ext == "docx":
        t = _texte_docx(data)
        images = _images_docx(data)
        if not t and not images:
            return False, "document illisible"
        lot.story().extend(_paragraphes(t, st.corps))
        if images:
            _ajouter_images(lot, [(f"{nom} › {n}", c) for n, c in images])
        return True, ""

    if ext in ("txt", "csv", "htm", "html", "log") or mime.startswith("text/"):
        t = data.decode("utf-8", "ignore")
        if ext in ("htm", "html") or mime == "text/html":
            t = _texte_html(t)
        lot.story().extend(_paragraphes(t, st.corps) or [Paragraph("Fichier vide.", st.vide)])
        return True, ""

    return False, "format non imprimable"


def _titre_sous(lot: _Lot, nom: str, parent: str) -> list:
    st = lot.st
    return [Paragraph(_t(f"Pièce jointe de « {parent} »").upper(), st.label),
            Paragraph(_t(nom), st.valeur), Spacer(1, 3 * mm)]


def _rattachement(f: dict, etapes: dict) -> str:
    s = etapes.get(f.get("suivi_id"))
    if s:
        texte = (s.get("texte") or "").strip().replace("\n", " ")
        if len(texte) > 90:
            texte = texte[:88] + "…"
        return f"Étape du {_date(s.get('date_action'))} · {texte}"
    return f"Pièce de la NC · ajoutée le {_date(f.get('uploaded_at'))}"


def ordonner(fichiers: List[dict], suivis: List[dict]) -> List[dict]:
    """Pièces de la NC d'abord, puis celles des étapes dans l'ordre chronologique."""
    rang = {s.get("id"): i for i, s in enumerate(
        sorted(suivis or [], key=lambda s: (s.get("date_action") or "", s.get("id") or 0)))}
    return sorted(fichiers, key=lambda f: (
        0 if not f.get("suivi_id") or f.get("suivi_id") not in rang else 1,
        rang.get(f.get("suivi_id"), -1), f.get("uploaded_at") or "", f.get("id") or 0))


def render_annexes(nc: dict, fichiers: List[dict]) -> tuple[Optional[bytes], list]:
    """Rend (PDF des annexes ou None, sommaire [(n, nom, rattachement, imprimé, remarque)])."""
    st = _Styles()
    suivis = nc.get("suivis") or []
    etapes = {s.get("id"): s for s in suivis}
    lot = _Lot(st)
    numero = 0
    for f in ordonner(fichiers, suivis):
        nom = f.get("original_name") or f.get("filename") or "fichier"
        chemin = f.get("path") or ""
        rattache = _rattachement(f, etapes)
        try:
            with open(chemin, "rb") as fh:
                data = fh.read()
        except OSError:
            lot.sommaire.append((None, nom, rattache, False, "fichier absent du serveur"))
            continue
        numero += 1
        if lot.segments:
            lot.courant = None
        titre = _titre_annexe(lot, numero, nom, rattache)
        lot.story().extend(titre)
        lot.titre_len, lot.etiquette = len(lot.story()), f"Annexe {numero} · {nom} · {rattache}"
        debut = len(lot.segments) - 1
        try:
            ok, remarque = _piece(lot, nom, data, f.get("mime_type") or "")
        except Exception:
            ok, remarque = False, "lecture impossible"
        if not ok:
            # Le titre seul ne mérite pas une page : on retire la page et on numérote sans.
            del lot.segments[debut:]
            lot.courant = None
            numero -= 1
            lot.sommaire.append((None, nom, rattache, False, remarque))
            continue
        lot.sommaire.append((numero, nom, rattache, True, remarque))

    if not any(imp for *_, imp, _ in lot.sommaire):
        return None, lot.sommaire
    return _assembler(lot, nc), lot.sommaire


def _assembler(lot: _Lot, nc: dict) -> bytes:
    from pypdf import PdfReader, PdfWriter
    st = lot.st
    numero = nc.get("numero") or ""

    def pied(c, doc):
        c.saveState()
        c.setStrokeColor(FILET)
        c.setLineWidth(0.5)
        c.line(MARGE, 12 * mm, W - MARGE, 12 * mm)
        c.setFont(st.police, 7.5)
        c.setFillColor(GRIS)
        c.drawString(MARGE, 8 * mm, _glyphes(f"Non-conformité {numero} · pièces jointes"))
        c.restoreState()

    ecrivain = PdfWriter()
    for segment in lot.segments:
        genre, contenu = segment[0], segment[1]
        if genre == "story":
            if not contenu:
                continue
            buf = io.BytesIO()
            SimpleDocTemplate(buf, pagesize=A4, leftMargin=MARGE, rightMargin=MARGE,
                              topMargin=MARGE, bottomMargin=18 * mm).build(
                contenu, onFirstPage=pied, onLaterPages=pied)
            lecteur = PdfReader(io.BytesIO(buf.getvalue()))
        else:
            lecteur = PdfReader(io.BytesIO(contenu))
            if lecteur.is_encrypted:
                lecteur.decrypt("")
            total = len(lecteur.pages)
            for i, page in enumerate(lecteur.pages, 1):
                try:
                    page.merge_page(_tampon(st, f"{numero} · {segment[2]} · page {i}/{total}",
                                            float(page.mediabox.width), float(page.mediabox.height)))
                except Exception:
                    pass
                ecrivain.add_page(page)
            continue
        for page in lecteur.pages:
            ecrivain.add_page(page)
    out = io.BytesIO()
    ecrivain.write(out)
    return out.getvalue()


def _tampon(st: _Styles, texte: str, largeur: float, hauteur: float):
    """Mention en pied d'une page de PDF joint, sur un fond blanc pour rester lisible."""
    from pypdf import PdfReader
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(largeur, hauteur))
    texte = _glyphes(texte)
    if len(texte) > 150:
        texte = texte[:148] + "…"
    c.setFont(st.police, 7)
    l = c.stringWidth(texte, st.police, 7)
    c.setFillColorRGB(1, 1, 1)
    c.rect(6 * mm - 2, 3 * mm - 2.5, l + 4, 9.5, stroke=0, fill=1)
    c.setFillColor(GRIS)
    c.drawString(6 * mm, 3 * mm, texte)
    c.save()
    return PdfReader(io.BytesIO(buf.getvalue())).pages[0]


def apercu_pdf(nom: str, data: bytes, mime: str = "", titre: str = "") -> Optional[bytes]:
    """Une pièce seule mise en PDF pour l'aperçu à l'écran (email, Word, texte…).

    Même rendu que les annexes imprimées, sans page de titre. None si le format
    ne s'imprime pas.
    """
    lot = _Lot(_Styles())
    lot.etiquette = nom
    try:
        ok, _ = _piece(lot, nom, data, mime)
    except Exception:
        return None
    if not ok:
        return None
    return _assembler(lot, {"numero": titre})


def fusionner(*pdfs: bytes) -> bytes:
    from pypdf import PdfReader, PdfWriter
    ecrivain = PdfWriter()
    for p in pdfs:
        if p:
            for page in PdfReader(io.BytesIO(p)).pages:
                ecrivain.add_page(page)
    out = io.BytesIO()
    ecrivain.write(out)
    return out.getvalue()
