"""
Générateur PDF — Fiche technique SIFA
Reprend la mise en page de la fiche technique Access (22/12/2026) : mêmes
filets, mêmes aplats, mêmes libellés, mêmes positions, relevées au dixième de
point sur les fiches 1027/0008 et 965/0003. S'y ajoutent les apports de
MySifa : la teinte des encres, le grammage et le bandeau d'écart avec l'OF.

Les libellés Access dont MySifa n'a pas la valeur (Coins, Tolerance,
Bobinettes complètes…) sont imprimés sans valeur : la case reste à remplir à
la main tant que le pont n'apporte pas la colonne.
"""
from __future__ import annotations

import re
from io import BytesIO
from typing import Any, Optional

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_LEFT


# ── Couleurs (relevées sur la fiche Access) ──────────────────────────
_ORANGE  = colors.Color(1.0, 0.92549, 0.623529)        # Nb front
_ROSE    = colors.Color(0.992157, 0.854902, 0.996078)  # matière, comptages
_JAUNE   = colors.Color(1.0, 1.0, 0.62)                # mandrin, enroulement
_WHITE   = colors.white
_BLACK   = colors.black
_GRIS    = colors.Color(0.6, 0.6, 0.6)                 # pointillés impression
_ALERTE    = colors.HexColor("#B91C1C")  # hex-ok : bandeau d'écart OF / fiche (PDF)

# Champ de la fiche remplacé par l'OF → colonnes imprimées concernées
# (cf. app/services/of_fiche_accord.fiche_affichee).
_COLONNES_SUBSTITUEES = {
    "machine": ("machine",),
    "format": ("format", "eti_laize", "eti_longueur"),
    "matiere": ("support",),
    "laize": ("laize",),
    "qte_au_mille": ("qte_au_mille",),
}

W, H = A4  # 595.28 x 841.89 pt

# Feuille de saisie à l'écran : la fiche Access n'occupe que la gauche de
# l'A4, le blanc de droite est coupé ; elle est plus haute que l'A4 parce que
# Particularités et Remarques y gardent la place de plusieurs lignes.
_MODELE_L, _MODELE_H = 516.0, 905.0

_REGULIER, _GRAS = "Helvetica", "Helvetica-Bold"


def _v(val: Any) -> str:
    """Une valeur telle qu'Access l'imprime : « 46,568 », jamais
    « 46.56800079345703 » (Access range ses réels en simple précision)."""
    if val is None or val == "":
        return ""
    if isinstance(val, float):
        txt = ("%.4f" % val).rstrip("0").rstrip(".").replace(".", ",")
        return "0" if txt in ("-0", "") else txt
    return " ".join(str(val).split())


def _date(val: Any) -> str:
    """« 2026-04-13 » (heure éventuelle ignorée) → « 13/04/2026 »."""
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(val or ""))
    return "%s/%s/%s" % (m.group(3), m.group(2), m.group(1)) if m else _v(val)


def _milliers(val: Any) -> str:
    """8000 → « 8 000 »."""
    try:
        return "{:,}".format(int(val)).replace(",", " ")
    except (TypeError, ValueError):
        return _v(val)


# ── Relevé des cases pour la feuille modifiable à l'écran ──────────────
#
# La fiche n'a pas de modèle figé comme l'OF : ses blocs descendent quand un
# texte s'allonge, et chaque case est dessinée par le code. Plutôt que de recopier ses positions à la main (et de
# les voir diverger au premier réglage), on fait dessiner une fiche dont
# chaque valeur est un marqueur « §colonne§ », et _Feuille note où elle
# l'écrit. Une case déplacée dans le PDF bouge donc aussi à l'écran.
_MARQUEUR = re.compile(r"§([a-z0-9_]+)§")


class _FicheMarqueurs(dict):
    """Fiche dont chaque colonne vaut son marqueur. Les clés internes
    (`_substitutions`) restent vides."""
    def get(self, cle, defaut=None):
        return None if str(cle).startswith("_") else "§%s§" % cle


def cases_du_modele() -> dict:
    """Où poser les cases modifiables de la fiche à l'écran.

    Mêmes conventions que `of_pdf_generator.cases_du_modele` : points PDF,
    origine en haut à gauche. `multi` = zone de texte sur plusieurs lignes.

    `textes` : les libellés, `y` étant leur ligne de base. L'écran les écrit
    lui-même, dans la police des cases ; dans l'image, ils se voyaient.
    """
    releve: list = []
    textes: list = []
    generate_fiche_pdf(_FicheMarqueurs(), _releve=releve, _modele=True, _textes=textes)
    vus = set()
    cases = []
    for r in releve:
        if r["cle"] in vus:
            continue
        vus.add(r["cle"])
        cases.append(r)
    return {"page": {"l": _MODELE_L, "h": _MODELE_H}, "cases": cases, "textes": textes}


_FOND_CACHE: dict = {}


def fond_png(echelle: float = 4.0, sans_texte: bool = False) -> bytes:
    """La fiche vierge en image : le fond de la feuille à l'écran.

    Échelle 4 (2 380 px de large, 02/12/2026) : à l'échelle 2, l'image était
    étirée sur un écran Retina et les libellés paraissaient flous à côté des
    valeurs, qui sont du vrai texte. L'écran demande l'image avec ?e=<échelle>
    pour ne pas garder l'ancienne en cache.

    Générée à la demande depuis ce même fichier, et gardée en mémoire tant
    qu'il ne change pas : aucun modèle à refaire à la main."""
    import os
    cle = (os.path.getmtime(__file__), echelle, sans_texte)
    if cle in _FOND_CACHE:
        return _FOND_CACHE[cle]
    import pypdfium2  # dépendance de pdfplumber, déjà installée
    doc = pypdfium2.PdfDocument(generate_fiche_pdf(
        {}, _modele=True, _textes=[] if sans_texte else None))
    try:
        image = doc[0].render(scale=echelle).to_pil()
    finally:
        doc.close()
    out = BytesIO()
    image.save(out, format="PNG", optimize=True)
    if len(_FOND_CACHE) > 3:
        _FOND_CACHE.clear()
    _FOND_CACHE[cle] = out.getvalue()
    return _FOND_CACHE[cle]


def _teinte(fiche: dict, pref: str, cref: str, encres: Optional[dict]) -> Optional[str]:
    """Teinte de la tête, calculée comme sur le BAT (Pantone, puis couleur)."""
    pantone = str(fiche.get(pref) or "").strip()
    nom = str(fiche.get(cref) or "").strip()
    if not (pantone or nom):
        return None
    from app.services.bat_etiquette import _guess_hex, _PANTONE_FALLBACK
    hx = _guess_hex(pantone, encres or {}, fallback=nom)
    return None if hx == _PANTONE_FALLBACK else hx


def _bandeau(c: canvas.Canvas, x: float, y: float, w: float, texte: str) -> float:
    """Bandeau rouge d'écart OF / fiche. Rend sa hauteur."""
    style = ParagraphStyle("alerte", fontName="Helvetica-Bold", fontSize=7.5,
                           leading=9.5, textColor=_WHITE, alignment=TA_LEFT)
    p = Paragraph(texte.replace("&", "&amp;").replace("<", "&lt;"), style)
    pad = 2 * mm
    _, h = p.wrap(w - 2 * pad, 40 * mm)
    hauteur = h + 2 * pad
    c.setFillColor(_ALERTE)
    c.rect(x, y - hauteur, w, hauteur, fill=1, stroke=0)
    p.drawOn(c, x + pad, y - hauteur + pad)
    c.setFillColor(_BLACK)
    return hauteur


def _couper(texte: str, largeur: float, police: str, taille: float) -> list:
    """Le texte en lignes ; les retours saisis sont gardés, et un mot plus
    large que la colonne (chemin réseau) est coupé au lieu de déborder."""
    lignes: list = []
    for ligne in simpleSplit(texte, police, taille, largeur):
        while stringWidth(ligne, police, taille) > largeur and len(ligne) > 1:
            n = len(ligne) - 1
            while n > 1 and stringWidth(ligne[:n], police, taille) > largeur:
                n -= 1
            lignes.append(ligne[:n])
            ligne = ligne[n:]
        lignes.append(ligne)
    return lignes


class _Feuille:
    """Pose textes et aplats aux ordonnées relevées sur Access.

    `top` est toujours celui de la fiche Access de référence (1027/0008),
    compté depuis le haut de la page. `d` est le décalage courant : il grandit
    quand un texte prend plusieurs lignes, et tout ce qui suit descend."""

    def __init__(self, c: canvas.Canvas, hauteur: float, releve: Optional[list],
                 textes: Optional[list] = None):
        self.c, self.h, self.releve, self.d = c, hauteur, releve, 0.0
        # Fourni : les libellés y sont notés au lieu d'être dessinés.
        self.textes = textes

    def y(self, top: float) -> float:
        return self.h - top - self.d

    def ecrire(self, x: float, top: float, texte: str, taille: float = 10,
               gras: bool = False, souligne: bool = False, droite: bool = False) -> None:
        police = _GRAS if gras else _REGULIER
        base = self.y(top) - 0.79 * taille
        if self.textes is not None:
            self.textes.append({"t": texte, "x": round(x, 1), "y": round(self.h - base, 1),
                                "taille": taille, "gras": gras})
        self.c.setFont(police, taille)
        if self.textes is None:
            (self.c.drawRightString if droite else self.c.drawString)(x, base, texte)
        if souligne:
            self.c.setLineWidth(0.9)
            self.c.line(x, base - 1.6, x + stringWidth(texte, police, taille), base - 1.6)

    def libelle(self, x: float, top: float, texte: str, deux_points: Optional[float] = None,
                taille: float = 10, gras: bool = False) -> None:
        self.ecrire(x, top, texte, taille, gras)
        if deux_points is not None:
            self.ecrire(deux_points, top, ":", taille, gras)

    def valeur(self, x: float, top: float, texte: str, droite: float, nom: str,
               taille: float = 10, lignes: int = 1, a_droite: bool = False,
               multi: bool = False, ecran: Optional[float] = None) -> int:
        """Écrit une valeur en gras entre x et `droite`. Une ligne trop longue
        se resserre jusqu'à 6 pt, puis se coupe avec « … » : elle n'écrit
        jamais sur la case voisine. `lignes` > 1 : retour à la ligne permis.
        `ecran` : police de la case à l'écran, qui ne se resserre pas seule.
        Rend le nombre de lignes écrites."""
        m = _MARQUEUR.search(texte or "")
        if m:
            if self.releve is not None:
                self.releve.append({
                    "cle": m.group(1),
                    # Coordonnées de l'écran : origine en haut à gauche, comme l'OF.
                    "x": round(x - 1.5, 1), "y": round(top + self.d - 1.6, 1),
                    "l": round(droite - x + 1.5, 1),
                    "h": round(lignes * taille * 1.18 + 1.6 if multi else taille + 3.2, 1),
                    "taille": ecran or taille, "gras": True, "libelle": nom,
                    **({"multi": True} if multi else {}),
                })
            return 1
        if not texte:
            return 1
        largeur = droite - x
        if lignes > 1:
            morceaux = _couper(texte, largeur, _GRAS, taille)
            for i, ligne in enumerate(morceaux):
                self.ecrire(x, top + i * _INTERLIGNE, ligne, taille, True)
            return max(1, len(morceaux))
        while taille > 6 and stringWidth(texte, _GRAS, taille) > largeur:
            taille -= 0.25
        if stringWidth(texte, _GRAS, taille) > largeur:
            while texte and stringWidth(texte + "…", _GRAS, taille) > largeur:
                texte = texte[:-1]
            texte += "…"
        self.ecrire(droite if a_droite else x, top, texte, taille, True, droite=a_droite)
        return 1

    def aplat(self, x0: float, top0: float, x1: float, top1: float, couleur) -> None:
        self.c.setFillColor(couleur)
        self.c.rect(x0, self.y(top1), x1 - x0, top1 - top0, fill=1, stroke=0)
        self.c.setFillColor(_BLACK)

    def cadre(self, x0: float, top0: float, x1: float, top1: float) -> None:
        self.c.setStrokeColor(_BLACK)
        self.c.setLineWidth(0.5)
        self.c.rect(x0, self.y(top1), x1 - x0, top1 - top0, fill=0, stroke=1)

    def filet(self, top: float) -> None:
        self.c.setFillColor(_BLACK)
        self.c.rect(24.5, self.y(top + 2), 467.5, 2, fill=1, stroke=0)

    def place(self, top: float, hauteur: float) -> None:
        """Page suivante si ce qui vient ne tient pas en bas de celle-ci."""
        if top + self.d + hauteur > self.h - 14:
            self.c.showPage()
            self.d = 28.0 - top


_INTERLIGNE = 11.85


def generate_fiche_pdf(fiche: dict, encres: Optional[dict] = None,
                       avertissement: Optional[str] = None,
                       _releve: Optional[list] = None, _modele: bool = False,
                       _textes: Optional[list] = None) -> bytes:
    """
    Génère le PDF d'une fiche technique à partir d'un dict de données.
    Retourne les bytes du PDF.

    ``encres`` : référentiel {clé: hex} (app.services.encres_couleurs.charger).
    Fourni, chaque ligne d'impression porte une pastille à la teinte de son encre.

    ``avertissement`` : écart avec l'OF du dossier, imprimé en bandeau sous le
    titre. Les colonnes listées dans ``fiche["_substitutions"]`` portent la
    mention « (OF) » : la valeur imprimée n'est pas celle de la fiche en base.

    ``_modele`` : la feuille de saisie à l'écran (cases_du_modele, fond_png).
    ``_textes`` : reçoit les libellés, qui ne sont alors pas dessinés.
    """
    buf = BytesIO()
    page = (W, H) if not _modele else (_MODELE_L, _MODELE_H)
    c = canvas.Canvas(buf, pagesize=page)
    p = _Feuille(c, page[1], _releve, _textes)

    substituees = {col for champ in (fiche.get("_substitutions") or [])
                   for col in _COLONNES_SUBSTITUEES.get(champ, ())}

    def _f(cle: str, forme=_v) -> str:
        brut = fiche.get(cle)
        if isinstance(brut, str) and _MARQUEUR.search(brut):
            return brut
        val = forme(brut)
        return f"{val} (OF)" if val and cle in substituees else val

    # ── En-tête ──────────────────────────────────────────────────────
    p.ecrire(213.5, 34.7, "Fiche technique", 14, True)
    p.libelle(26, 39.6, "Date création")
    # Celle d'Access ; à défaut, la création de la fiche dans MySifa.
    p.valeur(100.2, 39.3, _f("date_creation", _date) or _date(fiche.get("cree_le")),
             205, "Date création")
    p.libelle(26, 53.5, "REFERENCE", gras=True)
    p.valeur(100.2, 53.7, _f("reference"), 292, "Référence")
    p.libelle(295.2, 56.2, "Dernière modification le")
    p.valeur(448.3, 56.7, _f("date_modif", _date), 506, "Dernière modification le")

    if avertissement:
        p.d += _bandeau(c, 25, p.y(70), 467, avertissement) + 4

    # ── Format : étiquette, module, échenillage ──────────────────────
    p.filet(71.3)
    p.ecrire(29, 77.9, "FORMAT", 10, True, souligne=True)
    p.valeur(91.6, 77.9, _f("format"), 488, "Format")
    p.ecrire(29.3, 91, "ETIQUETTE", souligne=True)
    p.ecrire(153.5, 91, "MODULE", souligne=True)
    p.ecrire(275.8, 91, "ECHENILLAGE", souligne=True)
    p.aplat(153, 137.8, 274.8, 154.8, _ORANGE)

    p.libelle(29, 105.3, "Laize", 89)
    p.valeur(98.6, 105.7, _f("eti_laize"), 150, "Laize")
    p.libelle(29, 122.1, "Longueur", 89)
    p.valeur(98.6, 122.5, _f("eti_longueur"), 150, "Longueur")
    p.libelle(29, 140.1, "Rayons", 89)
    p.valeur(98.6, 140.5, _f("eti_rayons"), 150, "Rayons")

    p.libelle(153.5, 105.7, "Laize", 209.8)
    p.valeur(221, 106.1, _f("mod_laize"), 272, "Laize")
    p.libelle(153.5, 122.1, "Longueur", 209.8)
    p.valeur(221, 122.5, _f("mod_longueur"), 272, "Longueur")
    p.libelle(153.5, 140.9, "Nb front", 209.8, 12, True)
    p.valeur(221, 141, _f("mod_nb_front"), 272, "Nb front", 12)

    p.libelle(278, 103.1, "Latéral ext.", 349.2, 12, True)
    p.valeur(357.4, 103.1, _f("lateral_ext"), 418, "Latéral ext.", 12)
    p.libelle(278, 120.6, "Horizontal", 349.2)
    p.valeur(357.4, 120.6, _f("horizontal"), 418, "Horizontal")
    p.libelle(278, 140.9, "Latéral int.", 349.2, 12, True)
    p.valeur(357.4, 141, _f("lateral_int"), 418, "Latéral int.", 12)

    p.libelle(423.1, 102.5, "Coins")
    p.valeur(424, 115.5, _f("eti_coins"), 488, "Coins")
    p.libelle(423.1, 131.2, "Nb avance")
    p.valeur(424, 143.6, _f("mod_nb_avance"), 488, "Nb avance")

    p.libelle(29, 156.6, "Perforations", 89)
    p.valeur(98.4, 157.1, _f("eti_perforations"), 488, "Perforations")

    # ── Outils ───────────────────────────────────────────────────────
    # Le N° SIFA tient sur deux lignes au plus large (« 176-12-3 SH CO2 »).
    p.filet(170.3)
    p.ecrire(26, 176.8, "OUTIL 1", 10, True, souligne=True)
    p.valeur(100.6, 176.9, _f("outil1_forme"), 196, "Outil 1 — Forme")
    p.libelle(199.6, 177, "N° SIFA", 255.5)
    p.libelle(344, 176.4, "Laize", 417.5)
    p.valeur(428.8, 176.9, _f("outil1_laize"), 488, "Outil 1 — Laize")
    n = p.valeur(266.5, 177.5, _f("outil1_numero_sifa"), 341, "Outil 1 — N° SIFA", lignes=2, ecran=8.5)
    p.d += (n - 1) * _INTERLIGNE
    p.libelle(26, 191.9, "Machine", 89)
    p.valeur(100.2, 191.9, _f("machine"), 196, "Machine")
    p.libelle(344, 191.9, "Epaisseur", 417.5)
    p.valeur(428.8, 192.3, _f("outil1_epaisseur"), 488, "Outil 1 — Epaisseur")
    p.libelle(26, 208.4, "Nb dents", 89)
    p.valeur(100.2, 208.8, _f("outil1_nb_dents"), 196, "Outil 1 — Nb dents")
    p.libelle(199.4, 207, "Nb de front", 255.5)
    p.valeur(266.5, 207.2, _f("outil1_nb_front"), 341, "Outil 1 — Nb de front")
    p.libelle(344, 209.1, "Nb avance", 417.5)
    p.valeur(428.8, 209.4, _f("outil1_nb_avance"), 488, "Outil 1 — Nb avance")

    # La fiche de référence a un N° SIFA sur deux lignes à l'outil 2 et un
    # outil 3 vide : les ordonnées sont ramenées au cas d'une seule ligne.
    for i, dessus in ((2, 220.8), (3, 257.3)):
        p.filet(dessus)
        p.ecrire(26, dessus + 6.3, f"OUTIL {i}", 10, True, souligne=True)
        p.valeur(100.6, dessus + 6.5, _f(f"outil{i}_forme"), 196, f"Outil {i} — Forme")
        p.libelle(199.6, dessus + 6.1, "N° SIFA", 255.5)
        p.libelle(347, dessus + 6.1, "Epaisseur", 417.5)
        p.valeur(428.8, dessus + 6.5, _f(f"outil{i}_epaisseur"), 460, f"Outil {i} — Epaisseur")
        p.ecrire(462.7, dessus + 6.5, "µm")
        n = p.valeur(266.5, dessus + 6.5, _f(f"outil{i}_numero_sifa"), 341, f"Outil {i} — N° SIFA", lignes=2, ecran=8.5)
        p.d += (n - 1) * _INTERLIGNE
        p.libelle(26, dessus + 21.6, "Nb dents", 89)
        p.valeur(100.2, dessus + 21.8, _f(f"outil{i}_nb_dents"), 196, f"Outil {i} — Nb dents")
        p.libelle(199.4, dessus + 20.6, "Nb de front", 255.5)
        p.valeur(266.5, dessus + 20.8, _f(f"outil{i}_nb_front"), 341, f"Outil {i} — Nb de front")
        p.libelle(347, dessus + 20.4, "Nb avance", 417.5)
        p.valeur(428.8, dessus + 20.8, _f(f"outil{i}_nb_avance"), 488, f"Outil {i} — Nb avance")
    p.d -= 12.6  # le filet suivant : 306.6 sur la référence, 294.0 sur une ligne

    # ── Matière ──────────────────────────────────────────────────────
    p.filet(306.6)
    support = _f("support") or _f("matiere")
    marque = _MARQUEUR.search(support)
    n = 1 if marque else max(1, len(_couper(support, 266, _GRAS, 10)))
    plus = (n - 1) * _INTERLIGNE
    p.aplat(25.4, 310.8, 488.2, 325 + plus, _ROSE)
    p.cadre(67.9, 310.4, 337.6, 324.4 + plus)
    p.libelle(26, 312.7, "Support")
    p.valeur(69.5, 313.1, support, 335.5, "Support", lignes=4)
    p.libelle(344, 312.7, "Gl :")
    p.valeur(368, 313.1, _f("glassine"), 487, "Glassine")
    p.d += plus
    p.libelle(26, 327, "Rempl :")
    p.valeur(69.5, 327.4, _f("support_remplacement"), 335.5, "Support de remplacement")
    p.libelle(344, 327, "Rempl :")
    p.valeur(384, 327.4, _f("glassine_remplacement"), 487, "Glassine de remplacement")

    # Les deux laizes sont croisées par rapport au nom des colonnes, et c'est
    # voulu : `laize_optimale` reçoit `matlaizestandard`, la largeur de la
    # bobine, qu'Access imprime sous « L. optionnelle » (470 sur 1027/0008) ;
    # `laize_optionnelle` reçoit `matlaize`, imprimé « Laize optimale » (464).
    # Les colonnes ne s'échangent pas : besoins matières et OF lisent
    # `laize_optimale` comme largeur de bobine.
    p.libelle(26.5, 341.4, "Laize optimale", 92)
    p.valeur(100.8, 341.7, _f("laize_optionnelle"), 196, "Laize optimale")
    p.libelle(202.6, 340.7, "L. optionnelle", 275.8)
    p.valeur(289.9, 340.8, _f("laize_optimale"), 380, "L. optionnelle (bobine)")
    p.aplat(201.8, 352.3, 267, 366, _ROSE)
    p.aplat(287, 352.3, 487.4, 366, _ROSE)
    p.libelle(26.2, 356.1, "Longueur", 89)
    p.valeur(100.8, 356.4, _f("matiere_longueur"), 196, "Longueur matière")
    p.libelle(202, 354.5, "Adhésif", 275.8)
    p.valeur(289.9, 355, _f("adhesif"), 486, "Adhésif")
    p.aplat(201.8, 368, 367.3, 382, _ROSE)
    p.libelle(26.8, 370.3, "Protect", 89)
    p.valeur(100.8, 370.7, _f("matiere_protect"), 196, "Protect")
    p.libelle(202.8, 370.1, "Qté", 275.8)
    p.ecrire(225.4, 372.1, "au mille", 8)
    p.valeur(289.9, 370.6, _f("qte_au_mille"), 332, "Qté au mille", a_droite=True)
    p.ecrire(336.4, 370.6, "ml", 10, True)
    p.libelle(26.5, 386.5, "Epaisseur", 89)
    p.valeur(100.8, 386.6, _f("epaisseur"), 135, "Epaisseur")
    p.ecrire(137.5, 386.5, "µm")
    # Ajout de MySifa : absent de la fiche Access, imprimé s'il est connu.
    if _modele or _f("grammage"):
        p.libelle(202.8, 386.5, "Grammage", 275.8)
        p.valeur(289.9, 386.6, _f("grammage"), 332, "Grammage", a_droite=True)
        p.ecrire(336.4, 386.5, "g/m²")
    p.libelle(26.2, 401, "Divers", 89)
    p.valeur(100.8, 401.3, _f("matiere_divers"), 487, "Matière, divers")

    # ── Impression ───────────────────────────────────────────────────
    p.filet(414.1)
    p.ecrire(26.8, 417.7, "IMPRESSION", 10, True, souligne=True)
    p.libelle(109.2, 419.5, "Nb couleurs", 172.2)
    p.valeur(183, 419.9, _f("nb_couleurs"), 228, "Nb couleurs")
    p.libelle(231, 419.5, "Recto", 273.6)
    p.valeur(284.8, 419.9, _f("recto"), 340, "Recto")
    p.libelle(367.2, 419.5, "Verso", 412.9)
    p.valeur(424.2, 419.9, _f("verso"), 480, "Verso")
    for x, titre in ((66, "Pantone"), (138, "Couleur"), (200, "Anilox"), (264, "Composition")):
        p.ecrire(x, 430.8, titre)

    c.setStrokeColor(_GRIS)
    c.setLineWidth(0.4)
    c.setDash(1.6, 3.4)
    for top in (443.8, 458.2, 472.4, 486.6, 502.6):
        c.line(65, p.y(top), 489, p.y(top))
    c.line(261, p.y(431), 261, p.y(503))
    c.setDash()
    p.cadre(25.3, 446.5, 62.9, 475)
    p.cadre(25.3, 475, 62.9, 503.3)
    p.ecrire(26.3, 448.8, "Tête 1")
    p.ecrire(26.3, 477, "Tête 2")

    # Chaque tête a deux lignes sur la fiche. Access range la première dans
    # pant1, la seconde (nom de la teinte, suite de la composition) dans
    # pant2, et la Tête 2 commence à pant3 : `tete2_*` est donc la seconde
    # ligne de la Tête 1, et `tete3_*` la première de la Tête 2.
    for i, top, nom in ((1, 446, "Tête 1"), (2, 460.4, "Tête 1, ligne 2"), (3, 474.6, "Tête 2"),
                        (4, 488.9, "Tête 2, ligne 2")):
        p.valeur(66, top, _f(f"tete{i}_pantone"), 135, f"{nom} — Pantone")
        hx = _teinte(fiche, f"tete{i}_pantone", f"tete{i}_couleur", encres)
        p.valeur(138, top, _f(f"tete{i}_couleur"), 197 if _modele else 185, f"{nom} — Couleur")
        p.valeur(200, top, _f(f"tete{i}_anilox"), 259, f"{nom} — Anilox")
        p.valeur(264, top, _f(f"tete{i}_composition"), 489, f"{nom} — Composition", ecran=8)
        if hx:
            cote = 3.2 * mm
            try:
                c.setFillColor(colors.HexColor(hx))
            except ValueError:
                continue
            c.setStrokeColor(_BLACK)
            c.setLineWidth(0.3)
            c.rect(197 - cote, p.y(top + 5) - cote / 2, cote, cote, fill=1, stroke=1)
            c.setFillColor(_BLACK)
    # La remarque d'impression. `remarque` est le bloc REMARQUES du bas.
    p.libelle(29.4, 505, "Remarques", 108.8)
    p.valeur(114, 505.4, _f("impression_divers"), 489, "Remarques d'impression", ecran=9)

    # ── Conditionnement ──────────────────────────────────────────────
    p.filet(517.9)
    p.ecrire(26.2, 521.4, "CONDITIONNEMENT", 10, True, souligne=True)
    p.aplat(25.4, 533.6, 187, 546.8, _JAUNE)
    p.aplat(360, 533.6, 490.4, 546.8, _JAUNE)
    p.aplat(25.4, 548.5, 490.4, 562.4, _JAUNE)
    p.libelle(26.2, 535.6, "Mandrin dia", 97.4, 11, True)
    mandrin = _f("mandrin_dia")
    if mandrin:
        p.cadre(104.6, 533.5, 243.8, 548.4)
    p.valeur(106, 535.6, mandrin, 242, "Mandrin dia", 11)
    p.libelle(247.2, 535.7, "Mandrin long.")
    p.valeur(315.8, 536.1, _f("mandrin_longueur"), 357, "Mandrin long.")
    p.libelle(361.2, 535.7, "Nb étiq/bobin")
    p.valeur(432.2, 536.1, _f("nb_etiq_bobin", _milliers), 489, "Nb étiq/bobin")
    p.libelle(26.2, 550.6, "Enroulement", 97.4, 11, True)
    enroulement = _f("enroulement")
    if enroulement:
        p.cadre(104.6, 548.4, 241.6, 563.5)
    p.valeur(106, 550.6, enroulement, 240, "Enroulement", 11)
    p.libelle(250.2, 549.4, "Commentaires", taille=11)
    p.valeur(324, 550.6, _f("enroulement_commentaires"), 489, "Commentaires d'enroulement")
    p.libelle(26.4, 567.5, "Dia. ext.", 97.4)
    p.valeur(105.8, 567.9, _f("dia_ext"), 193, "Dia. ext.")
    p.libelle(196.2, 566.7, "Poids", 258.5)
    p.valeur(267, 567, _f("poids"), 336, "Poids")
    p.aplat(340.2, 564, 489.8, 578, _ROSE)
    p.libelle(340.8, 566.3, "Nb étiq (numéri)")
    p.valeur(432.2, 566.7, _f("nb_etiq_numerique", _milliers), 489, "Nb étiq (numéri)")
    p.libelle(26.2, 581.8, "Conditionnemnt", 97.4)
    p.valeur(105.8, 582.2, _f("conditionnement"), 488, "Conditionnement")
    p.libelle(26.4, 596.1, "Tolerance", 97.4)
    p.valeur(105.8, 596.5, _f("tolerance"), 298, "Tolérance")
    p.libelle(301.4, 596.1, "Bobinettes complètes", 400.4)
    p.valeur(406.8, 596.5, _f("bobinettes_completes"), 488, "Bobinettes complètes")
    p.libelle(26.4, 612.6, "Cartons", 97.4)
    p.libelle(267.1, 612.5, "Cales et sachets :")
    p.valeur(350, 612.8, _f("cales_sachets"), 488, "Cales et sachets")
    cartons = _f("cartons")
    n = p.valeur(106.4, 612.8, cartons, 256.5, "Cartons", lignes=3)
    plus = (n - 1) * _INTERLIGNE
    if cartons:
        p.cadre(105, 610.3, 257.8, 624.2 + plus)
    p.d += plus
    p.aplat(323.2, 625, 399.6, 639.1, _ROSE)
    p.aplat(405.6, 624.8, 491.2, 638.4, _ROSE)
    p.libelle(26.2, 626.9, "Nb au sol", 97.4)
    p.valeur(105.8, 627.2, _f("nb_au_sol"), 182, "Nb au sol")
    p.libelle(185.2, 626.9, "Nb étage", 247.4)
    p.valeur(258.6, 627.2, _f("nb_etage"), 320, "Nb étage")
    p.libelle(323.9, 627, "Nb / carton", 400.4)
    p.valeur(406.8, 627.1, _f("nb_bobines_carton"), 489, "Nb / carton")

    # ── Palettisation ────────────────────────────────────────────────
    p.filet(641.8)
    p.ecrire(26, 645.3, "Palettisation", 10, True)
    p.ecrire(182, 644.9, "Carton")
    p.ecrire(284.1, 644.9, "Carton")
    p.libelle(26, 659.2, "Type Palette", 94.2)
    p.valeur(105.7, 659, _f("palette_type"), 171, "Type Palette")
    p.libelle(173.4, 659.2, "Nbre au sol", 227.7)
    p.valeur(233, 659, _f("palette_nb_cartons_sol"), 258.4, "Cartons au sol", a_droite=True)
    p.libelle(261.5, 659.2, "Nbre en Hauteur", 338)
    p.valeur(343, 659, _f("palette_nb_cartons_hauteur"), 368.4, "Cartons en hauteur", a_droite=True)
    p.libelle(375.4, 659.2, "Hauteur Max", 435.4)
    p.valeur(441, 659, _f("palette_hauteur_max"), 476.5, "Hauteur Max", a_droite=True)
    p.ecrire(479.8, 659, "m")

    p.libelle(26.2, 677.5, "Particularités", 97.4)
    particularite = _texte(fiche, "particularite") or _texte(fiche, "notes")
    if _modele:
        # Six lignes à l'écran, la plus longue particularité connue.
        p.valeur(105.2, 677.8, particularite, 489, "Particularité", lignes=6, multi=True)
        p.d += 5 * _INTERLIGNE
    else:
        lignes = _couper(particularite, 372, _GRAS, 10) if particularite else []
        for i, ligne in enumerate(lignes):
            if i:
                p.d += _INTERLIGNE
            p.place(677.8, 10)
            p.ecrire(105.2, 677.8, ligne, 10, True)

    # ── Remarques, problèmes rencontrés : en page 2 s'il le faut ─────
    p.place(704.4, 30)
    p.filet(704.4)
    p.ecrire(26, 707.9, "REMARQUES", 10, True, souligne=True)
    remarque = _texte(fiche, "remarque")
    if _modele:
        p.valeur(26, 722.7, remarque, 489, "Remarques", 12, lignes=5, multi=True)
        p.d += 5 * 14.2 - 28.4
    else:
        for ligne in (_couper(remarque, 385, _GRAS, 12) if remarque else []):
            p.place(722.7, 12)
            p.ecrire(26, 722.7, ligne, 12, True)
            p.d += 14.2
        # Une fiche sans remarque garde le blanc d'Access ; remplie, le titre
        # suivant vient juste dessous.
        p.d -= 28.4 if remarque else 0
    p.place(759.5, 12)
    p.ecrire(26, 759.5, "DIFFERENTS PROBLEMES RENCONTRES", 10, True, souligne=True)
    problemes = _texte(fiche, "problemes")
    if _modele:
        p.valeur(26, 774.3, problemes, 489, "Problèmes rencontrés", lignes=3, multi=True)
    else:
        for ligne in (_couper(problemes, 460, _GRAS, 10) if problemes else []):
            p.place(774.3, 10)
            p.ecrire(26, 774.3, ligne, 10, True)
            p.d += _INTERLIGNE

    c.save()
    return buf.getvalue()


def _texte(fiche: dict, cle: str) -> str:
    """Texte libre : retours à la ligne gardés, contrairement à _v."""
    lignes = str(fiche.get(cle) or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join(" ".join(l.split()) for l in lignes).strip()
