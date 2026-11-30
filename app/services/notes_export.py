"""MySifa — Mes notes : export d'une note en PDF, en Word et en page imprimable.

Le contenu est la suite de blocs de la note (app/services/notes.py) ; le texte
riche est le sous-ensemble assaini (gras, italique, souligné, barré, code,
lien, retour à la ligne). Les images viennent de `note_images` (fichiers sous
UPLOAD_DIR). Le PDF sert aussi à l'impression sur une imprimante du réseau
(POST /api/print/pdf, entity_type « note »).
"""
from __future__ import annotations

import html as html_mod
import io
import os
import re
from html.parser import HTMLParser

from config import UPLOAD_DIR

# Teintes d'impression des styles de texte (papier blanc). hex-ok : couleurs
# d'export, hors thème de l'application — miroir clair de mysifa_notes_editeur.css.
COULEURS = {"rouge": "#dc2626", "orange": "#c2410c", "vert": "#15803d", "bleu": "#1d4ed8",  # hex-ok
            "violet": "#7e22ce", "rose": "#be185d", "gris": "#6b7280"}  # hex-ok
SURLIGNAGES = {"jaune": "#fde68a", "vert": "#bbf7d0", "bleu": "#bfdbfe", "rose": "#fbcfe8",  # hex-ok
               "orange": "#fed7aa", "gris": "#e5e7eb"}  # hex-ok
TAILLES = {"petit": 0.82, "grand": 1.3, "tres-grand": 1.7}
POLICES_CSS = {"serif": "Georgia,'Times New Roman',serif", "mono": "ui-monospace,Menlo,Consolas,monospace",
               "manuscrite": "'Segoe Print','Bradley Hand','Comic Sans MS',cursive"}

# Polices de la mise en forme libre (clé de notes.POLICES) → nom pour Word,
# police standard du PDF (None = police du document), italique de repli pour
# les écritures manuscrites que le PDF n'embarque pas.
POLICES_EXPORT = {
    "serif": ("Georgia", "Times-Roman", False), "mono": ("Consolas", "Courier", False),
    "manuscrite": ("Segoe Print", None, True),
    "arial": ("Arial", None, False), "verdana": ("Verdana", None, False), "tahoma": ("Tahoma", None, False),
    "trebuchet": ("Trebuchet MS", None, False), "georgia": ("Georgia", "Times-Roman", False),
    "times": ("Times New Roman", "Times-Roman", False), "garamond": ("Garamond", "Times-Roman", False),
    "palatino": ("Palatino Linotype", "Times-Roman", False), "courier": ("Courier New", "Courier", False),
    "consolas": ("Consolas", "Courier", False), "comic": ("Comic Sans MS", None, False),
    "brush": ("Brush Script MT", None, True), "impact": ("Impact", None, False),
}


def _jetons_style(style: str) -> list[str]:
    """Style en ligne d'un span (déjà validé par notes.style_admis) → jetons
    « c:#hex », « f:#hex », « t:12pt », « p:<clé de police> »."""
    from app.services.notes import POLICES, style_admis
    piles = {pile: cle for cle, pile in POLICES}
    out = []
    for decl in style_admis(style).split(";"):
        if ":" not in decl:
            continue
        prop, val = decl.split(":", 1)
        if prop == "color":
            out.append("c:" + val)
        elif prop == "background-color":
            out.append("f:" + val)
        elif prop == "font-size":
            out.append("t:" + val)
        elif prop == "font-family" and val in piles:
            out.append("p:" + piles[val])
    return out


# ── Texte riche → segments ────────────────────────────────────────────

class _Segments(HTMLParser):
    """'a <b>b</b><br>c' → [('a ', {}), ('b', {'b'}), ('\n', {}), ('c', {})] (+ lien)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.styles: list[str] = []
        self.lien: str | None = None
        self.spans: list[list[str]] = []
        self.out: list[tuple[str, frozenset, str | None]] = []

    def handle_starttag(self, tag, attrs):
        if tag == "br":
            self.out.append(("\n", frozenset(), None))
        elif tag in ("b", "i", "u", "s", "code"):
            self.styles.append(tag)
        elif tag == "a":
            self.lien = dict(attrs).get("href")
        elif tag == "span":
            a = dict(attrs)
            m = re.match(r"^nt-([cftp])-([a-z-]+)$", a.get("class") or "")
            jetons = ([f"{m.group(1)}:{m.group(2)}"] if m else []) + _jetons_style(a.get("style") or "")
            self.spans.append(jetons)
            self.styles.extend(jetons)

    def handle_endtag(self, tag):
        if tag == "span":
            for jeton in reversed(self.spans.pop() if self.spans else []):
                if jeton in self.styles:
                    self.styles.reverse()
                    self.styles.remove(jeton)
                    self.styles.reverse()
            return
        if tag in self.styles:
            self.styles.reverse()
            self.styles.remove(tag)
            self.styles.reverse()
        elif tag == "a":
            self.lien = None

    def handle_data(self, data):
        if data:
            # Un style imbriqué remplace celui de même famille (le plus intérieur gagne).
            familles: dict[str, str] = {}
            for st in self.styles:
                familles[st.split(":")[0] if ":" in st else st] = st
            self.out.append((data, frozenset(familles.values()), self.lien))


def segments(bloc_ou_html) -> list[tuple[str, frozenset, str | None]]:
    if isinstance(bloc_ou_html, dict):
        b = bloc_ou_html
        h = b.get("html") or html_mod.escape(b.get("texte") or "").replace("\n", "<br>")
    else:
        h = bloc_ou_html or ""
    p = _Segments()
    p.feed(h)
    p.close()
    return p.out


def style_de(st, taille_base: float = 11) -> dict:
    """Jetons de style d'un segment → valeurs prêtes à exporter :
    couleur et fond en #rrggbb, taille en points, police (clé de POLICES_EXPORT)."""
    out = {}
    for j in st:
        if ":" not in j:
            continue
        fam, val = j.split(":", 1)
        if fam == "c":
            if val in COULEURS:
                out["couleur"] = COULEURS[val]
            elif re.match(r"^#[0-9a-f]{6}$", val):
                out["couleur"] = val
        elif fam == "f":
            if val in SURLIGNAGES:
                out["fond"] = SURLIGNAGES[val]
            elif re.match(r"^#[0-9a-f]{6}$", val):
                out["fond"] = val
        elif fam == "t":
            if val in TAILLES:
                out["taille"] = round(taille_base * TAILLES[val], 1)
            else:
                m = re.match(r"^(\d{1,2})pt$", val)
                if m:
                    out["taille"] = float(m.group(1))
        elif fam == "p" and val in POLICES_EXPORT:
            out["police"] = val
    return out


def styles_cellule(b: dict, r: int, c: int) -> dict:
    try:
        jetons = str((b.get("styles") or [])[r][c] or "").split()
    except (IndexError, TypeError):
        jetons = []
    out = {}
    for j in jetons:
        fam, _, val = j.partition("-")
        if fam == "fond" and val in SURLIGNAGES:
            out["fond"] = val
        elif fam == "al":
            out["aligne"] = val
    return out


def chemin_image(conn, image_id) -> tuple[str, str] | None:
    row = conn.execute("SELECT chemin, mime FROM note_images WHERE id=?", (int(image_id or 0),)).fetchone()
    if not row:
        return None
    p = os.path.join(UPLOAD_DIR, row["chemin"])
    return (p, row["mime"]) if os.path.isfile(p) else None


def blocs_visibles(blocs: list[dict]) -> list[dict]:
    """Tous les blocs, dans l'ordre : un export montre aussi le contenu replié."""
    return [b for b in blocs if isinstance(b, dict)]


# ── Mise en page du PDF (« Convertir en PDF ») ─────────────────────────

OPTIONS_PDF = {
    "garde": False,          # page de garde (logo, organisation, titre, auteur, date)
    "sommaire": False,       # sommaire automatique depuis les titres
    "numeros": False,        # titres numérotés 1. / 1.1 / 1.1.1
    "entete": True,          # en-tête (organisation, titre) et pied (date, page x / n)
    "orientation": "portrait",
    "taille": "normal",      # compact | normal | grand
    "marges": "normales",    # etroites | normales | larges
    "sous_pages": False,     # sous-pages à la suite, chacune en section
    "annexes": False,        # PDF joints fusionnés en fin de document
    "sous_titre": "",
}
TAILLES_TEXTE = {"compact": 9.5, "normal": 10.5, "grand": 12.0}
MARGES_MM = {"etroites": 12, "normales": 18, "larges": 25}


def options_pdf(brut: dict | None) -> dict:
    """Options reçues (paramètres d'adresse) → options validées, défauts compris."""
    brut = brut or {}
    out = dict(OPTIONS_PDF)

    def oui(v):
        return str(v).strip().lower() in ("1", "true", "oui", "on")
    for cle in ("garde", "sommaire", "numeros", "entete", "sous_pages", "annexes"):
        if cle in brut:
            out[cle] = oui(brut[cle])
    if brut.get("orientation") in ("portrait", "paysage"):
        out["orientation"] = brut["orientation"]
    if brut.get("taille") in TAILLES_TEXTE:
        out["taille"] = brut["taille"]
    if brut.get("marges") in MARGES_MM:
        out["marges"] = brut["marges"]
    out["sous_titre"] = " ".join(str(brut.get("sous_titre") or "").split())[:160]
    return out


# ── Tableaux : ligne de total (miroir de l'éditeur) ───────────────────

_NOMBRE_RE = re.compile(r"^[-+]?\d+(?:[.,]\d+)?$")


def nombre(texte: str):
    """« 1 234,50 € » → (1234.5, 2, True) ; None si la cellule n'est pas un nombre."""
    t = (texte or "").strip()
    euro = t.endswith("€")
    t = t.rstrip("€").strip()
    for blanc in (" ", " ", " "):
        t = t.replace(blanc, "")
    if not _NOMBRE_RE.match(t):
        return None
    deci = len(re.split(r"[.,]", t)[1]) if re.search(r"[.,]", t) else 0
    return float(t.replace(",", ".")), deci, euro


def format_nombre(v: float, deci: int, euro: bool = False) -> str:
    s = f"{v:,.{min(deci, 3)}f}".replace(",", " ").replace(".", ",")
    return s + (" €" if euro else "")


def totaux_tableau(b: dict) -> list[str] | None:
    """Ligne de total d'un tableau (b["total"]) : somme des colonnes dont toutes
    les cellules remplies sont des nombres ; « Total » dans la première
    colonne si elle n'est pas numérique."""
    if not b.get("total"):
        return None
    from app.services.notes import texte_depuis_html
    lignes = b.get("lignes") or []
    if not lignes:
        return None
    nb = max(len(l) for l in lignes)
    corps = lignes[1:] if b.get("entete") else lignes
    out = []
    for c in range(nb):
        vals = [texte_depuis_html(l[c]).strip() if c < len(l) else "" for l in corps]
        remplis = [v for v in vals if v]
        lus = [nombre(v) for v in remplis]
        if remplis and all(x is not None for x in lus):
            out.append(format_nombre(sum(x[0] for x in lus), max(x[1] for x in lus), any(x[2] for x in lus)))
        else:
            out.append("")
    if out and not out[0]:
        out[0] = "Total"
    return out


def titres_de(blocs: list[dict]) -> list[tuple[int, str]]:
    """(niveau 0-2, texte) des titres de la note, pour un sommaire."""
    return [(int(b["type"][1]) - 1, (b.get("texte") or "").strip()) for b in blocs
            if b.get("type") in ("h1", "h2", "h3") and (b.get("texte") or "").strip()]


def numeroteur():
    """Numéros de titres 1. / 1.1 / 1.1.1 au fil du document."""
    compte = [0, 0, 0]

    def suivant(niveau: int) -> str:
        compte[niveau] += 1
        for k in range(niveau + 1, 3):
            compte[k] = 0
        return ".".join(str(max(1, n)) for n in compte[:niveau + 1]) + ("." if niveau == 0 else "")
    return suivant


def taille_lisible(n: int) -> str:
    n = int(n or 0)
    if n >= 1024 * 1024:
        return f"{n / 1024 / 1024:.1f} Mo".replace(".", ",")
    if n >= 1024:
        return f"{round(n / 1024)} Ko"
    return f"{n} o"


def chemin_fichier(conn, fichier_id) -> str | None:
    try:
        row = conn.execute("SELECT chemin FROM note_fichiers WHERE id=?", (int(fichier_id or 0),)).fetchone()
    except Exception:  # table absente (base pas encore migrée)
        return None
    if not row:
        return None
    p = os.path.join(UPLOAD_DIR, row["chemin"])
    return p if os.path.isfile(p) else None


# ── Page imprimable (HTML) ────────────────────────────────────────────

def _romain(n: int) -> str:
    out = ""
    for v, l in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"),
                 (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        while n >= v:
            out += l
            n -= v
    return out


def _lettres(n: int) -> str:
    out = ""
    while n > 0:
        n, r = divmod(n - 1, 26)
        out = chr(97 + r) + out
    return out


def marque_num(n: int, retrait: int) -> str:
    """Numéro d'une liste selon son niveau : 1. puis a. puis i. (miroir de l'éditeur)."""
    niveau = (retrait or 0) % 3
    return (str(n) if niveau == 0 else _lettres(n) if niveau == 1 else _romain(n)) + "."


def marques_num(blocs: list[dict]) -> list:
    """Numéro affiché de chaque bloc « num » (None pour les autres). Une liste
    continue sous ses sous-éléments plus en retrait, comme dans l'éditeur."""
    out = []
    for i, b in enumerate(blocs):
        if b.get("type") != "num":
            out.append(None)
            continue
        r = int(b.get("retrait") or 0)
        n = 1
        for j in range(i - 1, -1, -1):
            rj = int(blocs[j].get("retrait") or 0)
            if rj > r:
                continue
            if rj < r or blocs[j].get("type") != "num":
                break
            n += 1
        out.append(marque_num(n, r))
    return out


def html_note(titre: str, blocs: list[dict], auteur: str = "", date: str = "") -> str:
    """Corps HTML d'une note pour l'impression navigateur. Les HTML de blocs sont
    déjà assainis par le serveur ; les textes bruts sont échappés ici."""
    esc = html_mod.escape
    out = []
    vis = blocs_visibles(blocs)
    marques = marques_num(vis)
    for k, b in enumerate(vis):
        t = b.get("type")
        num = marques[k]
        r = int(b.get("retrait") or 0)
        regles = []
        if r:
            regles.append(f"margin-left:{r * 1.4}em")
        if b.get("aligne") in ("centre", "droite", "justifie"):
            regles.append("text-align:" + {"centre": "center", "droite": "right", "justifie": "justify"}[b["aligne"]])
        style = f' style="{";".join(regles)}"' if regles else ""
        contenu = b.get("html") or esc(b.get("texte") or "").replace("\n", "<br>")
        if t in ("h1", "h2", "h3"):
            out.append(f"<{t}{style}>{contenu}</{t}>")
        elif t == "todo":
            out.append(f'<p class="todo{" coche" if b.get("coche") else ""}"{style}><span class="case">{"☑" if b.get("coche") else "☐"}</span> {contenu}</p>')
        elif t == "puce":
            out.append(f'<p class="liste"{style}>•&nbsp; {contenu}</p>')
        elif t == "num":
            out.append(f'<p class="liste"{style}>{num}&nbsp; {contenu}</p>')
        elif t == "citation":
            out.append(f"<blockquote{style}>{contenu}</blockquote>")
        elif t == "encadre":
            out.append(f'<div class="encadre"{style}>{contenu}</div>')
        elif t == "code":
            out.append(f"<pre{style}>{esc(b.get('texte') or '')}</pre>")
        elif t == "sep":
            out.append("<hr>")
        elif t == "bascule":
            out.append(f'<p class="bascule"{style}>▾ {contenu}</p>')
        elif t == "page":
            out.append(f'<p class="page"{style}>▤ {esc(b.get("texte") or "Sous-page")}</p>')
        elif t == "fichier":
            out.append(f'<p class="fichier"{style}><b>Pièce jointe</b> {esc(b.get("nom") or b.get("texte") or "document")}'
                       f' <span class="meta">· {esc(taille_lisible(b.get("taille")))}</span></p>')
        elif t == "sommaire":
            items = "".join(f'<li style="margin-left:{n * 1.4}em">{esc(x)}</li>' for n, x in titres_de(vis))
            if items:
                out.append(f'<div class="sommaire"><b>Sommaire</b><ul>{items}</ul></div>')
        elif t == "image":
            largeur = int(b.get("largeur") or 100)
            leg = esc(b.get("legende") or "")
            out.append(f'<figure{style}><img src="/api/postits/images/{int(b.get("ref") or 0)}" style="width:{largeur}%" alt="{leg}">'
                       + (f"<figcaption>{leg}</figcaption>" if leg else "") + "</figure>")
        elif t == "tableau":
            lignes = b.get("lignes") or []
            corps = []
            for i, l in enumerate(lignes):
                tag = "th" if i == 0 and b.get("entete") else "td"
                cellules = []
                for j, cel in enumerate(l):
                    sc = styles_cellule(b, i, j)
                    css = []
                    if sc.get("fond"):
                        css.append("background:" + SURLIGNAGES[sc["fond"]])
                    if sc.get("aligne") in ("centre", "droite", "justifie"):
                        css.append("text-align:" + {"centre": "center", "droite": "right", "justifie": "justify"}[sc["aligne"]])
                    attr = f' style="{";".join(css)}"' if css else ""
                    cellules.append(f"<{tag}{attr}>{cel}</{tag}>")
                corps.append("<tr>" + "".join(cellules) + "</tr>")
            total = totaux_tableau(b)
            if total:
                corps.append('<tr class="total">' + "".join(f"<td><b>{esc(v)}</b></td>" for v in total) + "</tr>")
            out.append(f'<table{style}>{"".join(corps)}</table>')
        else:
            out.append(f"<p{style}>{contenu}</p>")
    entete = f'<div class="meta">{esc(auteur)}{" · " if auteur and date else ""}{esc(date)}</div>' if (auteur or date) else ""
    return f"<h1 class=\"titre\">{esc(titre or 'Sans titre')}</h1>{entete}" + "\n".join(out)


# ── PDF (reportlab) ───────────────────────────────────────────────────

_POLICE = None


def _police():
    """DejaVu Sans si présente (flèches, cases à cocher), sinon Vera de reportlab."""
    global _POLICE
    if _POLICE:
        return _POLICE
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    import reportlab

    candidats = [
        ("/usr/share/fonts/truetype/dejavu", "DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans-Oblique.ttf", "DejaVuSans-BoldOblique.ttf"),
        (os.path.join(os.path.dirname(reportlab.__file__), "fonts"), "Vera.ttf", "VeraBd.ttf", "VeraIt.ttf", "VeraBI.ttf"),
    ]
    for dossier, n, g, i, gi in candidats:
        chemins = [os.path.join(dossier, f) for f in (n, g, i, gi)]
        if all(os.path.isfile(c) for c in chemins):
            noms = ("NoteTexte", "NoteTexte-Gras", "NoteTexte-Ital", "NoteTexte-GrasItal")
            for nom, c in zip(noms, chemins):
                pdfmetrics.registerFont(TTFont(nom, c))
            from reportlab.lib.fonts import addMapping
            addMapping("NoteTexte", 0, 0, "NoteTexte")
            addMapping("NoteTexte", 1, 0, "NoteTexte-Gras")
            addMapping("NoteTexte", 0, 1, "NoteTexte-Ital")
            addMapping("NoteTexte", 1, 1, "NoteTexte-GrasItal")
            _POLICE = ("NoteTexte", TTFont("_test", chemins[0]))
            return _POLICE
    _POLICE = ("Helvetica", None)
    return _POLICE


_REPLI = {"→": "->", "←": "<-", "↔": "<->", "⇒": "=>", "☐": "[ ]", "☑": "[x]", "▾": "v", "▤": "", "≠": "!=",
          "≥": ">=", "≤": "<=", "•": "-", "◦": "-"}


def _glyphes(texte: str) -> str:
    """Remplace les signes que la police ne sait pas dessiner."""
    _, face = _police()
    if face is None:
        return "".join(_REPLI.get(c, c) for c in texte)
    cmap = face.face.charToGlyph
    return "".join(c if (ord(c) in cmap or c in "\n\t ") else _REPLI.get(c, "?") for c in texte)


def _para_xml(segs, taille_base: float = 10.5) -> str:
    """Segments → balisage Paragraph de reportlab."""
    morceaux = []
    for txt, st, lien in segs:
        t = html_mod.escape(_glyphes(txt)).replace("\n", "<br/>")
        if "code" in st:
            t = f'<font face="Courier">{t}</font>'
        sty = style_de(st, taille_base)
        attrs = []
        if sty.get("couleur"):
            attrs.append(f'color="{sty["couleur"]}"')
        if sty.get("fond"):
            attrs.append(f'backColor="{sty["fond"]}"')
        if sty.get("taille"):
            attrs.append(f'size="{sty["taille"]}"')
        _nom, face, penche = POLICES_EXPORT.get(sty.get("police"), (None, None, False))
        if face:
            attrs.append(f'face="{face}"')
        if attrs:
            t = f'<font {" ".join(attrs)}>{t}</font>'
        if penche:
            t = f"<i>{t}</i>"
        if "b" in st:
            t = f"<b>{t}</b>"
        if "i" in st:
            t = f"<i>{t}</i>"
        if "u" in st:
            t = f"<u>{t}</u>"
        if "s" in st:
            t = f"<strike>{t}</strike>"
        if lien and re.match(r"^(https?://|mailto:)", lien):
            t = f'<a href="{html_mod.escape(lien)}" color="#0e7490">{t}</a>'  # hex-ok : lien dans le PDF
        morceaux.append(t)
    return "".join(morceaux)


def pdf_note(conn, titre: str, blocs: list[dict], auteur: str = "", date: str = "",
             options: dict | None = None, sections: list[tuple[str, list[dict]]] | None = None) -> bytes:
    """PDF mis en page d'une note. `sections` : sous-pages (titre, blocs) placées
    à la suite quand l'option « sous_pages » est cochée."""
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas as rl_canvas
    from reportlab.platypus import (BaseDocTemplate, CondPageBreak, Frame, HRFlowable, Image, KeepTogether,
                                    NextPageTemplate, PageBreak, PageTemplate, Paragraph, Preformatted,
                                    Spacer, Table, TableStyle)
    from reportlab.platypus.tableofcontents import TableOfContents

    from config import APP_ORG_NAME, NOTES_PDF_LOGO

    o = options_pdf(options) if not (options and options.get("_valide")) else options
    police, _ = _police()
    encre = colors.HexColor("#1f2937")  # hex-ok : encre du PDF
    discret = colors.HexColor("#6b7280")  # hex-ok : texte secondaire du PDF
    filet = colors.HexColor("#d1d5db")  # hex-ok : filets du PDF
    fond = colors.HexColor("#f3f4f6")  # hex-ok : fonds du PDF
    accent = colors.HexColor("#0e7490")  # hex-ok : accent du PDF (titres, filets de garde)
    alignements = {"centre": TA_CENTER, "droite": TA_RIGHT, "justifie": TA_JUSTIFY}

    page = landscape(A4) if o["orientation"] == "paysage" else A4
    marge = MARGES_MM[o["marges"]] * mm
    base = TAILLES_TEXTE[o["taille"]]
    haut = marge + (8 * mm if o["entete"] else 0)
    bas = marge + (4 * mm if o["entete"] else 0)
    largeur_utile = page[0] - 2 * marge
    hauteur_utile = page[1] - haut - bas
    titre_doc = (titre or "Sans titre").strip() or "Sans titre"
    logo = NOTES_PDF_LOGO if NOTES_PDF_LOGO and os.path.isfile(NOTES_PDF_LOGO) else None

    def st(nom, taille, avant=2, apres=3, couleur=encre, retrait=0, aligne=None, interligne=1.35):
        return ParagraphStyle(nom, fontName=police, fontSize=taille, leading=taille * interligne,
                              spaceBefore=avant, spaceAfter=apres, textColor=couleur,
                              leftIndent=retrait, alignment=alignements.get(aligne, TA_LEFT))

    # Sommaire : reportlab le remplit au second passage (multiBuild).
    toc = TableOfContents()
    toc.dotsMinLevel = 0
    toc.levelStyles = [st("toc0", base, avant=3, apres=1), st("toc1", base - 0.5, retrait=6 * mm, avant=1, apres=1),
                       st("toc2", base - 1, retrait=12 * mm, avant=0, apres=1, couleur=discret)]
    toc_place = [False]
    annexes: list[tuple[str, str]] = []   # (nom, chemin) des PDF joints
    compteur = [0]

    def titre_flowable(niveau: int, xml: str, texte: str, aligne=None, retrait=0):
        taille = {0: base * 1.55, 1: base * 1.28, 2: base * 1.1}[niveau]
        p = Paragraph(f"<b>{xml}</b>", st(f"h{niveau}", taille, avant=base * (1.1 if niveau else 1.4), apres=3,
                                          couleur=accent if niveau == 0 else encre, retrait=retrait, aligne=aligne))
        compteur[0] += 1
        p._toc = (niveau, texte, f"h{compteur[0]}")
        return [CondPageBreak(base * 5), p]

    def sommaire_flux():
        toc_place[0] = True
        return [Paragraph("<b>Sommaire</b>", st("som", base * 1.28, avant=4, apres=6, couleur=accent)), toc,
                Spacer(1, base)]

    def rendre(liste: list[dict], decalage: int = 0, numero=None) -> list:
        flux = []
        vis = blocs_visibles(liste)
        marques = marques_num(vis)
        for k, b in enumerate(vis):
            t = b.get("type")
            retrait = int(b.get("retrait") or 0) * 7 * mm
            segs = segments(b)
            aligne = b.get("aligne")
            if t in ("h1", "h2", "h3"):
                niveau = min(2, int(t[1]) - 1 + decalage)
                texte = (b.get("texte") or "").strip()
                prefixe = (numero(niveau) + " ") if numero and texte else ""
                flux += titre_flowable(niveau, html_mod.escape(_glyphes(prefixe)) + _para_xml(segs, base),
                                       prefixe + texte, aligne, retrait)
            elif t in ("todo", "puce", "num", "bascule"):
                prefixe = {"todo": ("☑ " if b.get("coche") else "☐ "), "puce": "• ", "num": f"{marques[k]} ",
                           "bascule": "▾ "}[t]
                corps = _para_xml(segs, base)
                if t == "todo" and b.get("coche"):
                    corps = f'<font color="#9ca3af"><strike>{corps}</strike></font>'  # hex-ok : case cochée
                if t == "bascule":
                    corps = f"<b>{corps}</b>"
                flux.append(Paragraph(html_mod.escape(_glyphes(prefixe)) + corps,
                                      st("l", base, retrait=retrait + 3 * mm, aligne=aligne)))
            elif t == "citation":
                flux.append(Paragraph(f"<i>{_para_xml(segs, base)}</i>",
                                      st("c", base, couleur=discret, retrait=retrait + 6 * mm, aligne=aligne)))
            elif t == "encadre":
                tb = Table([[Paragraph(_para_xml(segs, base), st("e", base, aligne=aligne))]],
                           colWidths=[largeur_utile - retrait])
                tb.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), fond), ("LINEBEFORE", (0, 0), (0, -1), 2.2, accent),
                                        ("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                                        ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
                tb.hAlign = "RIGHT" if retrait else "LEFT"
                flux += [Spacer(1, 3), tb, Spacer(1, 3)]
            elif t == "code":
                flux.append(Preformatted(_glyphes(b.get("texte") or ""), ParagraphStyle(
                    "pre", fontName="Courier", fontSize=base - 1.5, leading=(base - 1.5) * 1.3, leftIndent=retrait + 4 * mm,
                    backColor=fond, spaceBefore=3, spaceAfter=3)))
            elif t == "sep":
                flux.append(HRFlowable(width="100%", thickness=0.6, color=filet, spaceBefore=6, spaceAfter=6))
            elif t == "sommaire":
                if not toc_place[0]:
                    flux += sommaire_flux()
            elif t == "page":
                if not o["sous_pages"]:
                    flux.append(Paragraph(html_mod.escape(_glyphes("▤ Sous-page : " + (b.get("texte") or ""))),
                                          st("pg", base, couleur=discret, retrait=retrait)))
            elif t == "fichier":
                nom = b.get("nom") or b.get("texte") or "document"
                mention = ""
                if o["annexes"] and b.get("ext") == "pdf":
                    chemin = chemin_fichier(conn, b.get("ref"))
                    if chemin:
                        annexes.append((nom, chemin))
                        mention = f" — annexe {len(annexes)}"
                ligne = Paragraph(
                    f'<font color="#0e7490"><b>{html_mod.escape(_glyphes("Pièce jointe"))}</b></font>  '  # hex-ok : accent
                    f"{html_mod.escape(_glyphes(nom))}"
                    f'<font color="#6b7280">  ·  {html_mod.escape(taille_lisible(b.get("taille")))}'  # hex-ok : secondaire
                    f"{html_mod.escape(mention)}</font>", st("pj", base - 0.5, avant=0, apres=0))
                tb = Table([[ligne]], colWidths=[largeur_utile - retrait])
                tb.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, filet), ("LEFTPADDING", (0, 0), (-1, -1), 8),
                                        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
                tb.hAlign = "RIGHT" if retrait else "LEFT"
                flux += [Spacer(1, 3), tb, Spacer(1, 3)]
            elif t == "image":
                fichier = chemin_image(conn, b.get("ref"))
                if not fichier:
                    continue
                try:
                    from reportlab.lib.utils import ImageReader
                    lir = ImageReader(fichier[0])
                    iw, ih = lir.getSize()
                    w = (largeur_utile - retrait) * max(20, min(100, int(b.get("largeur") or 100))) / 100
                    h = w * ih / iw if iw else w
                    plafond = hauteur_utile * 0.8
                    if h > plafond:
                        w, h = w * plafond / h, plafond
                    im = Image(fichier[0], width=w, height=h)
                    im.hAlign = {"centre": "CENTER", "droite": "RIGHT"}.get(aligne, "LEFT")
                    morceaux = [Spacer(1, 4), im]
                    if b.get("legende"):
                        morceaux.append(Paragraph(html_mod.escape(_glyphes(b["legende"])),
                                                  st("lg", base - 2, couleur=discret,
                                                     aligne=aligne if aligne in ("centre", "droite") else None)))
                    flux.append(KeepTogether(morceaux))
                except Exception:
                    flux.append(Paragraph("[image illisible]", st("ie", base - 1.5, couleur=discret)))
            elif t == "tableau":
                lignes = b.get("lignes") or []
                if not lignes:
                    continue
                nb = max(len(l) for l in lignes)
                taille_cel = base - 1
                donnees = []
                for r, l in enumerate(lignes):
                    rang = []
                    for c, cel in enumerate((l + [""] * nb)[:nb]):
                        xml = _para_xml(segments(cel), taille_cel) or ""
                        if r == 0 and b.get("entete"):
                            xml = f"<b>{xml}</b>"
                        rang.append(Paragraph(xml, st("cel", taille_cel, avant=0, apres=0,
                                                      aligne=styles_cellule(b, r, c).get("aligne"))))
                    donnees.append(rang)
                total = totaux_tableau(b)
                if total:
                    donnees.append([Paragraph(f"<b>{html_mod.escape(v)}</b>", st(
                        "tot", taille_cel, avant=0, apres=0, aligne=None if c == 0 else "droite"))
                        for c, v in enumerate(total)])
                largeur = largeur_utile - retrait
                tb = Table(donnees, colWidths=[largeur / nb] * nb, repeatRows=1 if b.get("entete") else 0)
                style = [("GRID", (0, 0), (-1, -1), 0.5, filet), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                         ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
                if b.get("entete"):
                    style.append(("BACKGROUND", (0, 0), (-1, 0), fond))
                if total:
                    style += [("BACKGROUND", (0, -1), (-1, -1), fond), ("LINEABOVE", (0, -1), (-1, -1), 1, encre)]
                for r in range(len(lignes)):
                    for c in range(nb):
                        f = styles_cellule(b, r, c).get("fond")
                        if f:
                            style.append(("BACKGROUND", (c, r), (c, r), colors.HexColor(SURLIGNAGES[f])))
                tb.setStyle(TableStyle(style))
                tb.hAlign = "RIGHT" if retrait else "LEFT"
                flux += [Spacer(1, 4), tb, Spacer(1, 4)]
            else:
                flux.append(Paragraph(_para_xml(segs, base) or "&nbsp;", st("p", base, retrait=retrait, aligne=aligne)))
        return flux

    numero = numeroteur() if o["numeros"] else None
    flux: list = []
    if o["garde"]:
        flux.append(Spacer(1, hauteur_utile * 0.18))
        if logo:
            try:
                from reportlab.lib.utils import ImageReader
                iw, ih = ImageReader(logo).getSize()
                lh = 18 * mm
                im = Image(logo, width=lh * iw / ih if ih else lh, height=lh)
                im.hAlign = "LEFT"
                flux += [im, Spacer(1, 6 * mm)]
            except Exception:
                pass
        flux.append(Paragraph(html_mod.escape(_glyphes(APP_ORG_NAME)).upper(),
                              st("go", base, couleur=discret, apres=4 * mm)))
        flux.append(HRFlowable(width="30%", thickness=2, color=accent, hAlign="LEFT", spaceAfter=6 * mm))
        flux.append(Paragraph(f"<b>{html_mod.escape(_glyphes(titre_doc))}</b>", st("gt", base * 2.6, interligne=1.15, apres=4 * mm)))
        if o["sous_titre"]:
            flux.append(Paragraph(html_mod.escape(_glyphes(o["sous_titre"])), st("gs", base * 1.4, couleur=discret, apres=4 * mm)))
        flux.append(Spacer(1, hauteur_utile * 0.12))
        for libelle, valeur in (("Rédigé par", auteur), ("Date", date)):
            if valeur:
                flux.append(Paragraph(f'<font color="#6b7280">{libelle}</font>   {html_mod.escape(_glyphes(valeur))}',  # hex-ok
                                      st("gm", base, apres=2)))
        flux += [NextPageTemplate("corps"), PageBreak()]
    else:
        flux.append(Paragraph(f"<b>{html_mod.escape(_glyphes(titre_doc))}</b>", st("t", base * 1.9, avant=0, apres=4,
                                                                                interligne=1.2)))
        meta = " · ".join(x for x in (o["sous_titre"], auteur, date) if x)
        if meta:
            flux.append(Paragraph(html_mod.escape(_glyphes(meta)), st("m", base - 1.5, couleur=discret, apres=10)))
    a_un_bloc_sommaire = any(b.get("type") == "sommaire" for b in blocs)
    if o["sommaire"] and not a_un_bloc_sommaire:
        flux += sommaire_flux()
        if o["garde"]:
            flux.append(PageBreak())
    flux += rendre(blocs, 0, numero)
    if o["sous_pages"]:
        for s_titre, s_blocs in sections or []:
            texte = (s_titre or "Sans titre").strip()
            prefixe = (numero(0) + " ") if numero else ""
            flux += [PageBreak()] + titre_flowable(0, html_mod.escape(_glyphes(prefixe + texte)), prefixe + texte)
            flux += rendre(s_blocs, 1, numero)
    if annexes:
        flux += titre_flowable(0, "Annexes", "Annexes")
        for k, (nom, _) in enumerate(annexes, 1):
            flux.append(Paragraph(html_mod.escape(_glyphes(f"Annexe {k} — {nom}")), st("ax", base)))

    # Pied « page x / n » : le total n'est connu qu'à la fin, d'où ce canevas
    # qui garde chaque page et numérote à l'enregistrement.
    garde = o["garde"]
    entete = o["entete"]

    class CanevasNumerote(rl_canvas.Canvas):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self._pages = []

        def showPage(self):
            self._pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._pages)
            for etat in self._pages:
                self.__dict__.update(etat)
                n = self._pageNumber
                if entete and not (garde and n == 1):
                    self.saveState()
                    self.setFont(police, 8)
                    self.setFillColor(discret)
                    self.drawRightString(page[0] - marge, marge * 0.55, f"Page {n} / {total}")
                    self.restoreState()
                super().showPage()
            super().save()

    def decor(canvas, doc):
        if not entete:
            return
        canvas.saveState()
        canvas.setFont(police, 8)
        canvas.setFillColor(discret)
        y = page[1] - marge * 0.75
        x = marge
        if logo:
            try:
                canvas.drawImage(logo, x, y - 1.2 * mm, height=4.5 * mm, width=14 * mm, preserveAspectRatio=True,
                                 anchor="w", mask="auto")
                x += 16 * mm
            except Exception:
                pass
        canvas.drawString(x, y, _glyphes(APP_ORG_NAME))
        canvas.drawRightString(page[0] - marge, y, _glyphes(titre_doc[:90]))
        canvas.setStrokeColor(filet)
        canvas.setLineWidth(0.5)
        canvas.line(marge, y - 2.6 * mm, page[0] - marge, y - 2.6 * mm)
        canvas.drawString(marge, marge * 0.55, _glyphes(" · ".join(x for x in (auteur, date) if x)))
        canvas.restoreState()

    class Document(BaseDocTemplate):
        def beforeDocument(self):
            self._niveau_plan = -1

        def afterFlowable(self, f):
            info = getattr(f, "_toc", None)
            if not info:
                return
            niveau, texte, cle = info
            self.canv.bookmarkPage(cle)
            # Le plan du PDF refuse un saut de niveau (0 → 2).
            niveau_plan = min(niveau, self._niveau_plan + 1)
            self._niveau_plan = niveau_plan
            self.canv.addOutlineEntry(_glyphes(texte)[:120], cle, level=niveau_plan, closed=False)
            self.notify("TOCEntry", (niveau, _glyphes(texte), self.page, cle))

    tampon = io.BytesIO()
    cadre = Frame(marge, bas, largeur_utile, hauteur_utile, id="corps", leftPadding=0, rightPadding=0,
                  topPadding=0, bottomPadding=0)
    cadre_garde = Frame(marge, marge, largeur_utile, page[1] - 2 * marge, id="garde", leftPadding=0,
                        rightPadding=0, topPadding=0, bottomPadding=0)
    modeles = [PageTemplate("corps", [cadre], onPage=decor)]
    if garde:
        modeles.insert(0, PageTemplate("garde", [cadre_garde]))
    doc = Document(tampon, pagesize=page, pageTemplates=modeles, leftMargin=marge, rightMargin=marge,
                   topMargin=haut, bottomMargin=bas, title=titre_doc, author=auteur or "", subject=o["sous_titre"],
                   creator=APP_ORG_NAME)
    if toc_place[0]:
        doc.multiBuild(flux, canvasmaker=CanevasNumerote)
    else:
        doc.build(flux, canvasmaker=CanevasNumerote)
    pdf = tampon.getvalue()
    if annexes:
        pdf = _fusionner(pdf, [c for _, c in annexes])
    return pdf


def _fusionner(pdf: bytes, chemins: list[str]) -> bytes:
    """Ajoute à la fin les pages des PDF joints ; un PDF illisible est ignoré."""
    from pypdf import PdfReader, PdfWriter
    w = PdfWriter()
    w.append(PdfReader(io.BytesIO(pdf)))
    for c in chemins:
        try:
            w.append(PdfReader(c))
        except Exception:
            continue
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


# ── Word (python-docx) ────────────────────────────────────────────────

def docx_note(conn, titre: str, blocs: list[dict], auteur: str = "", date: str = "") -> bytes:
    from docx import Document
    from docx.enum.text import WD_COLOR_INDEX
    from docx.shared import Cm, Pt, RGBColor

    doc = Document()
    doc.core_properties.title = titre or "Note"
    if auteur:
        doc.core_properties.author = auteur
    doc.add_heading(titre or "Sans titre", level=0)
    if auteur or date:
        p = doc.add_paragraph(" · ".join(x for x in (auteur, date) if x))
        p.runs[0].font.size = Pt(9)
        p.runs[0].font.color.rgb = RGBColor(0x6B, 0x72, 0x80)

    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    surligne = {"jaune": WD_COLOR_INDEX.YELLOW, "vert": WD_COLOR_INDEX.BRIGHT_GREEN, "bleu": WD_COLOR_INDEX.TURQUOISE,
                "rose": WD_COLOR_INDEX.PINK, "orange": WD_COLOR_INDEX.YELLOW, "gris": WD_COLOR_INDEX.GRAY_25}
    index_surligne = {v: surligne[k] for k, v in SURLIGNAGES.items()}

    def fond_run(run, hexa):
        """Surlignage : couleur exacte en trame (Word n'a que 16 surligneurs)."""
        if hexa in index_surligne:
            run.font.highlight_color = index_surligne[hexa]
            return
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), hexa.lstrip("#"))
        run._r.get_or_add_rPr().append(shd)
    aligne_docx = {"centre": WD_ALIGN_PARAGRAPH.CENTER, "droite": WD_ALIGN_PARAGRAPH.RIGHT,
                   "justifie": WD_ALIGN_PARAGRAPH.JUSTIFY}

    def rgb(h):
        h = h.lstrip("#")
        return RGBColor(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))

    def remplir(par, segs):
        for txt, st, lien in segs:
            sty = style_de(st)
            morceaux = txt.split("\n")
            for k, m in enumerate(morceaux):
                if k:
                    par.add_run().add_break()
                if not m:
                    continue
                run = par.add_run(m)
                run.bold = "b" in st or None
                run.italic = "i" in st or None
                run.underline = "u" in st or bool(lien) or None
                run.font.strike = "s" in st or None
                if "code" in st:
                    run.font.name = "Consolas"
                    run.font.highlight_color = WD_COLOR_INDEX.GRAY_25
                if lien:
                    run.font.color.rgb = RGBColor(0x0E, 0x74, 0x90)
                if sty.get("couleur"):
                    run.font.color.rgb = rgb(sty["couleur"])
                if sty.get("fond"):
                    fond_run(run, sty["fond"])
                if sty.get("taille"):
                    run.font.size = Pt(sty["taille"])
                if sty.get("police"):
                    run.font.name = POLICES_EXPORT[sty["police"]][0]

    vis = blocs_visibles(blocs)
    marques = marques_num(vis)
    for k, b in enumerate(vis):
        t = b.get("type")
        retrait = Cm(0.7 * int(b.get("retrait") or 0))
        num = marques[k]
        segs = segments(b)
        if t in ("h1", "h2", "h3"):
            par = doc.add_heading("", level={"h1": 1, "h2": 2, "h3": 3}[t])
            remplir(par, segs)
        elif t == "puce":
            par = doc.add_paragraph(style="List Bullet")
            remplir(par, segs)
        elif t == "num":
            par = doc.add_paragraph()
            par.add_run(f"{num} ")
            remplir(par, segs)
        elif t == "todo":
            par = doc.add_paragraph()
            par.add_run("☑ " if b.get("coche") else "☐ ")
            remplir(par, segs)
        elif t == "bascule":
            par = doc.add_paragraph()
            par.add_run("▾ ").bold = True
            remplir(par, [(x, st | {"b"}, l) for x, st, l in segs])
        elif t == "citation":
            par = doc.add_paragraph(style="Quote") if "Quote" in [s.name for s in doc.styles] else doc.add_paragraph()
            remplir(par, segs)
        elif t == "encadre":
            tb = doc.add_table(rows=1, cols=1)
            tb.style = "Table Grid"
            remplir(tb.cell(0, 0).paragraphs[0], segs)
            par = None
        elif t == "code":
            par = doc.add_paragraph()
            run = par.add_run(b.get("texte") or "")
            run.font.name = "Consolas"
            run.font.size = Pt(9)
        elif t == "sep":
            par = doc.add_paragraph("―" * 30)
        elif t == "page":
            par = doc.add_paragraph("Sous-page : " + (b.get("texte") or ""))
        elif t == "fichier":
            par = doc.add_paragraph()
            par.add_run("Pièce jointe ").bold = True
            par.add_run(f'{b.get("nom") or b.get("texte") or "document"} · {taille_lisible(b.get("taille"))}')
        elif t == "sommaire":
            par = None
            doc.add_paragraph().add_run("Sommaire").bold = True
            for n, x in titres_de(vis):
                doc.add_paragraph(x).paragraph_format.left_indent = Cm(0.7 * n)
        elif t == "image":
            par = None
            fichier = chemin_image(conn, b.get("ref"))
            if fichier and fichier[1] != "image/webp":
                try:
                    doc.add_picture(fichier[0], width=Cm(16 * max(20, min(100, int(b.get("largeur") or 100))) / 100))
                    if b.get("aligne") in aligne_docx:
                        doc.paragraphs[-1].alignment = aligne_docx[b["aligne"]]
                    if b.get("legende"):
                        doc.add_paragraph(b["legende"]).runs[0].italic = True
                except Exception:
                    doc.add_paragraph("[image illisible]")
            else:
                doc.add_paragraph("[image non exportable en Word (WebP)]" if fichier else "[image absente]")
        elif t == "tableau":
            par = None
            lignes = b.get("lignes") or []
            if lignes:
                nb = max(len(l) for l in lignes)
                total = totaux_tableau(b)
                tb = doc.add_table(rows=len(lignes) + (1 if total else 0), cols=nb)
                tb.style = "Table Grid"
                for c, v in enumerate(total or []):
                    tb.cell(len(lignes), c).paragraphs[0].add_run(v).bold = True
                for r, l in enumerate(lignes):
                    for c, cel in enumerate((l + [""] * nb)[:nb]):
                        sg = segments(cel)
                        if r == 0 and b.get("entete"):
                            sg = [(x, st | {"b"}, li) for x, st, li in sg]
                        cellule = tb.cell(r, c)
                        remplir(cellule.paragraphs[0], sg)
                        sc = styles_cellule(b, r, c)
                        if sc.get("aligne") in aligne_docx:
                            cellule.paragraphs[0].alignment = aligne_docx[sc["aligne"]]
                        if sc.get("fond"):
                            ombre = OxmlElement("w:shd")
                            ombre.set(qn("w:val"), "clear")
                            ombre.set(qn("w:fill"), SURLIGNAGES[sc["fond"]].lstrip("#"))
                            cellule._tc.get_or_add_tcPr().append(ombre)
        else:
            par = doc.add_paragraph()
            remplir(par, segs)
        if par is not None and retrait:
            par.paragraph_format.left_indent = retrait
        if par is not None and b.get("aligne") in aligne_docx:
            par.alignment = aligne_docx[b["aligne"]]
    tampon = io.BytesIO()
    doc.save(tampon)
    return tampon.getvalue()


def nom_fichier(titre: str, ext: str) -> str:
    base = re.sub(r"[^\w\- ]+", "", (titre or "note"), flags=re.UNICODE).strip().replace(" ", "_")[:60] or "note"
    return f"{base}.{ext}"
