"""
Feuille aide conducteur — fiche de poste + suivi des palettes (07/12/2026).

La fiche technique sert au conducteur : outils, anilox, encres, tolérances.
L'aide conducteur, en bout de machine, n'a besoin que de ce qui sert à
conditionner : mandrin, nombre de fronts, module, étiquettes par bobine,
bobines par carton, cartons par palette, étages, type de palette,
particularités. Cette feuille les reprend en gros caractères, puis donne une
grille où cocher chaque palette faite et noter un commentaire.

Deux points d'entrée :
- `donnees_depuis_fiche(conn, fiche_id, of_id)` : depuis une fiche (le
  planning connaît la fiche du dossier et l'OF actif) ;
- `donnees_depuis_of(conn, of_id)` : depuis un OF, fiche retrouvée par la
  règle commune (`of_depuis_fiche.completer_of`).

Les valeurs de la fiche font foi, sauf quand l'OF plus récent la contredit
sur le format ou la machine (`of_fiche_accord.fiche_affichee`), comme
l'aperçu de la fiche technique. Lecture seule.

Les quantités (étiquettes, bobines, cartons, palettes) viennent de l'OF.
Sans OF, la grille est laissée vierge : on ne devine pas un nombre de
palettes.
"""
from __future__ import annotations

import math
import re
from datetime import datetime
from io import BytesIO
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

W, H = A4

_NOIR = colors.black
_GRIS = colors.HexColor("#555555")        # hex-ok : PDF imprimé
_GRIS_CLAIR = colors.HexColor("#EDEDED")  # hex-ok : PDF imprimé
_FILET = colors.HexColor("#999999")       # hex-ok : PDF imprimé

# Lignes vierges ajoutées sous les palettes prévues (reliquat, palette refaite).
LIGNES_EN_PLUS = 3
# Au-delà, l'OF est probablement faux : on n'imprime pas 400 lignes.
PALETTES_MAX = 80


# ── Mise en forme ───────────────────────────────────────────────────

def _vide(v: Any) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def _nombre(v: Any) -> Optional[float]:
    if _vide(v):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"-?\d+(?:[.,]\d+)?", str(v).replace(" ", "").replace(" ", ""))
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", "."))
    except ValueError:
        return None


def fnum(v: Any, dec: int = 2) -> str:
    """22.56 → « 22,56 » ; 1000 → « 1 000 » ; 1.649999 → « 1,65 »."""
    n = _nombre(v)
    if n is None:
        return ""
    if abs(n - round(n)) < 10 ** -(dec + 1):
        s = "{:,}".format(int(round(n))).replace(",", " ")
        return s
    s = ("{:,.%df}" % dec).format(n).rstrip("0").rstrip(".")
    return s.replace(",", " ").replace(".", ",")


def _txt(v: Any) -> str:
    if _vide(v):
        return ""
    if isinstance(v, float):
        return fnum(v)
    return str(v).strip()


def _avec_unite(v: Any, unite: str) -> str:
    """Valeur numérique → « 22,56 mm » ; texte libre (« Tube 1500x40 ») tel quel."""
    if _vide(v):
        return ""
    if isinstance(v, (int, float)):
        return "%s %s" % (fnum(v), unite)
    return str(v).strip()


def _entier(v: Any) -> Optional[int]:
    n = _nombre(v)
    if n is None or n <= 0:
        return None
    return int(round(n))


def _etiq_par_bobine(ft: Dict[str, Any], of: Dict[str, Any]) -> Optional[int]:
    """`nb_etiq_bobin`, absent d'une fiche sur deux : à défaut le texte du
    conditionnement (« Bobine de 1 000 étiquettes »), puis l'OF
    (étiquettes ÷ bobines)."""
    n = _entier(ft.get("nb_etiq_bobin"))
    if n:
        return n
    for src in (ft.get("conditionnement"), of.get("conditionnement")):
        if _vide(src):
            continue
        # « Bobine de 3.000 étiquettes » ; pas « Paravent de 1 000 plis de 1 étiquette ».
        m = re.search(r"bobines?\s+de\s+(\d[\d\s .]*?)\s*(?:etiq|étiq)", str(src), re.I)
        if m:
            n = _entier(re.sub(r"[\s .]", "", m.group(1)))
            if n:
                return n
    q, b = _nombre(of.get("qte_etiquettes")), _nombre(of.get("qte_bobines"))
    if q and b:
        return int(round(q / b))
    return None


# ── Données ─────────────────────────────────────────────────────────

def _dossier(conn, of_id: Any) -> Dict[str, Any]:
    if not of_id:
        return {}
    try:
        r = conn.execute(
            """SELECT pe.reference, pe.client, pe.date_livraison, m.nom AS machine_nom
                 FROM planning_entries pe
                 LEFT JOIN machines m ON m.id = pe.machine_id
                WHERE pe.of_import_id = ?
                   OR pe.id IN (SELECT planning_entry_id FROM planning_of_links
                                 WHERE of_import_id = ?)
                ORDER BY CASE WHEN pe.of_import_id = ? THEN 0 ELSE 1 END, pe.id DESC
                LIMIT 1""",
            (of_id, of_id, of_id),
        ).fetchone()
    except Exception:
        return {}
    return dict(r) if r else {}


def construire(ft: Dict[str, Any], of: Optional[Dict[str, Any]] = None,
               dossier: Optional[Dict[str, Any]] = None,
               avertissement: Optional[str] = None) -> Dict[str, Any]:
    """Tout ce que la feuille imprime, calculé une fois (testable sans PDF)."""
    ft = dict(ft or {})
    of = dict(of or {})
    dossier = dict(dossier or {})

    def ft_ou_of(col_ft: str, col_of: Optional[str] = None) -> Any:
        v = ft.get(col_ft)
        if _vide(v) and col_of:
            v = of.get(col_of)
        return v

    fronts = _entier(ft.get("outil1_nb_front")) or _entier(of.get("nb_fronts"))
    etiq_bob = _etiq_par_bobine(ft, of)

    bob_sol = _entier(ft.get("nb_au_sol"))
    bob_etages = _entier(ft.get("nb_etage"))
    bob_carton = _entier(ft.get("nb_bobines_carton")) or (
        bob_sol * bob_etages if bob_sol and bob_etages else None)

    cart_couche = _entier(ft.get("palette_nb_cartons_sol"))
    cart_etages = _entier(ft.get("palette_nb_cartons_hauteur"))
    cart_palette = cart_couche * cart_etages if cart_couche and cart_etages else None

    palette_type = ft_ou_of("palette_type", "palette_type")
    if _vide(palette_type):
        if not _vide(of.get("palette_europe")):
            palette_type = "Europe"
        elif not _vide(of.get("palette_perdues")):
            palette_type = "Perdue"

    eti_l, eti_h = _nombre(ft.get("eti_laize")), _nombre(ft.get("eti_longueur"))
    if eti_l and eti_h:
        etiquette = "%s × %s mm" % (fnum(eti_l), fnum(eti_h))
    else:
        etiquette = _txt(ft.get("format") or of.get("format"))

    # ── Quantités de l'OF et palettes prévues
    qte_etiq = _entier(of.get("qte_etiquettes"))
    qte_bob = _entier(of.get("qte_bobines"))
    if not qte_bob and qte_etiq and etiq_bob:
        qte_bob = math.ceil(qte_etiq / etiq_bob)
    nb_cartons = _entier(of.get("nb_cartons"))
    if not nb_cartons and qte_bob and bob_carton:
        nb_cartons = math.ceil(qte_bob / bob_carton)
    nb_palettes = _entier(of.get("nb_palettes"))
    if not nb_palettes and nb_cartons and cart_palette:
        nb_palettes = math.ceil(nb_cartons / cart_palette)
    if nb_palettes and nb_palettes > PALETTES_MAX:
        nb_palettes = None

    palettes: List[Dict[str, Any]] = []
    if nb_palettes:
        reste, reste_bob = nb_cartons, qte_bob
        for i in range(nb_palettes):
            cartons = bobines = None
            if cart_palette and reste is not None:
                cartons = min(cart_palette, reste) if i < nb_palettes - 1 else reste
                reste = max(0, reste - (cartons or 0))
                if cartons is not None and cartons <= 0:
                    cartons = None
            if cartons and bob_carton:
                bobines = cartons * bob_carton
                # Dernier carton souvent incomplet : on s'arrête au total de l'OF.
                if reste_bob is not None:
                    bobines = min(bobines, reste_bob) if i < nb_palettes - 1 else reste_bob
                    reste_bob = max(0, reste_bob - bobines)
                    bobines = bobines or None
            palettes.append({"numero": i + 1, "cartons": cartons, "bobines": bobines})

    particularites = [
        _txt(x) for x in (ft.get("particularite"), ft.get("remarque"),
                          of.get("particularites"), of.get("observations"))
        if not _vide(x)
    ]
    vus, uniques = set(), []
    for p in particularites:
        cle = p.lower()
        if cle not in vus:
            vus.add(cle)
            uniques.append(p)

    return {
        "reference": _txt(of.get("reference")) or _txt(ft.get("reference")),
        "fiche_reference": _txt(ft.get("reference")),
        "libelle": _txt(ft.get("libelle")),
        "of_numero": _txt(of.get("of_numero")),
        "dossier": _txt(dossier.get("reference")),
        "client": _txt(dossier.get("client")),
        "machine": _txt(dossier.get("machine_nom") or ft.get("machine") or of.get("machine")),
        "delai": _txt(of.get("delai_client") or dossier.get("date_livraison"))[:10],
        "avertissement": avertissement,
        # Bobine
        "mandrin": _txt(ft_ou_of("mandrin_dia", "mandrins_dia")),
        "mandrin_longueur": _avec_unite(ft_ou_of("mandrin_longueur", "mandrin_longueur"), "mm"),
        "fronts": fronts,
        "module_longueur": _avec_unite(ft.get("mod_longueur"), "mm"),
        "module_largeur": _avec_unite(ft.get("mod_laize"), "mm"),
        "etiquette": etiquette,
        "enroulement": _txt(ft.get("enroulement")),
        "etiq_bobine": etiq_bob,
        "dia_ext": _avec_unite(ft.get("dia_ext"), "mm"),
        # Carton
        "carton": _txt(ft_ou_of("cartons", "cartons_type")),
        "bob_carton": bob_carton,
        "bob_sol": bob_sol,
        "bob_etages": bob_etages,
        "cales_sachets": _txt(ft_ou_of("cales_sachets", "cales_sachets")),
        # Palette
        "palette_type": _txt(palette_type),
        "cart_couche": cart_couche,
        "cart_etages": cart_etages,
        "cart_palette": cart_palette,
        "hauteur_max": _avec_unite(ft.get("palette_hauteur_max"), "m"),
        "particularites": uniques,
        # Quantités
        "qte_etiquettes": qte_etiq,
        "qte_bobines": qte_bob,
        "nb_cartons": nb_cartons,
        "nb_palettes": nb_palettes,
        "palettes": palettes,
    }


def donnees_depuis_fiche(conn, fiche_id: int, of_id: Optional[int] = None) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM fiches_techniques WHERE id=?", (fiche_id,)).fetchone()
    if not row:
        return None
    ft, of, avert = dict(row), None, None
    if of_id:
        r = conn.execute("SELECT * FROM of_imports WHERE id=?", (of_id,)).fetchone()
        of = dict(r) if r else None
        if of:
            from app.services import of_fiche_accord
            acc = of_fiche_accord.charger(conn, of_id, fiche_id)
            if acc and not acc["verdict"]["accord"]:
                ft = of_fiche_accord.fiche_affichee(acc["fiche"], acc["of"], acc["verdict"])
                avert = acc["verdict"]["message"]
    return construire(ft, of, _dossier(conn, of_id), avert)


def donnees_depuis_of(conn, of_id: int) -> Optional[Dict[str, Any]]:
    r = conn.execute("SELECT * FROM of_imports WHERE id=?", (of_id,)).fetchone()
    if not r:
        return None
    from app.services.of_depuis_fiche import completer_of
    complet = completer_of(conn, dict(r))
    fiche_id = complet.get("_fiche_id")
    if fiche_id:
        return donnees_depuis_fiche(conn, int(fiche_id), of_id)
    # Pas de fiche : l'OF seul (conditionnement d'Access), grille quand même.
    return construire({}, complet, _dossier(conn, of_id))


# ── PDF ─────────────────────────────────────────────────────────────

ML, MR, MT, MB = 12 * mm, 12 * mm, 12 * mm, 14 * mm
PW = W - ML - MR


def _ajuster(c: canvas.Canvas, texte: str, police: str, taille: float, largeur: float) -> float:
    """Réduit la taille jusqu'à ce que le texte tienne (7 pt au plus petit)."""
    while taille > 7 and c.stringWidth(texte, police, taille) > largeur:
        taille -= 0.5
    return taille


def _couper(c: canvas.Canvas, texte: str, police: str, taille: float, largeur: float) -> List[str]:
    lignes: List[str] = []
    for para in str(texte).splitlines() or [""]:
        mots, cur = para.split(), ""
        for m in mots:
            essai = (cur + " " + m).strip()
            if c.stringWidth(essai, police, taille) <= largeur:
                cur = essai
            else:
                if cur:
                    lignes.append(cur)
                cur = m
        lignes.append(cur)
    return lignes


def _case(c: canvas.Canvas, x: float, y: float, w: float, h: float,
          libelle: str, valeur: str, detail: str = "", fort: bool = False) -> None:
    """Une case : libellé en petit, valeur en gros. (x, y) = coin haut gauche."""
    c.setStrokeColor(_NOIR)
    c.setLineWidth(1.2 if fort else 0.6)
    if fort:
        c.setFillColor(_GRIS_CLAIR)
        c.rect(x, y - h, w, h, stroke=1, fill=1)
    else:
        c.rect(x, y - h, w, h, stroke=1, fill=0)
    c.setFillColor(_GRIS)
    c.setFont("Helvetica", 7.5)
    c.drawString(x + 2.2 * mm, y - 4 * mm, libelle.upper())
    val = valeur or "—"
    taille = _ajuster(c, val, "Helvetica-Bold", 15 if fort else 13, w - 4.4 * mm)
    c.setFillColor(_NOIR if valeur else _FILET)
    c.setFont("Helvetica-Bold", taille)
    c.drawString(x + 2.2 * mm, y - h + (4.8 * mm if detail else 3 * mm), val)
    if detail:
        c.setFillColor(_GRIS)
        c.setFont("Helvetica", 7.5)
        c.drawString(x + 2.2 * mm, y - h + 1.6 * mm, detail)


def _titre_section(c: canvas.Canvas, y: float, texte: str) -> float:
    c.setFillColor(_NOIR)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(ML, y - 4 * mm, texte.upper())
    c.setStrokeColor(_NOIR)
    c.setLineWidth(0.8)
    c.line(ML, y - 5.2 * mm, ML + PW, y - 5.2 * mm)
    return y - 7 * mm


def _entete(c: canvas.Canvas, d: Dict[str, Any], suite: bool = False) -> float:
    y = H - MT
    c.setFillColor(_NOIR)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(ML, y - 6 * mm, "Feuille aide conducteur" + (" (suite)" if suite else ""))
    ref = d.get("reference") or ""
    c.setFont("Helvetica-Bold", 16)
    c.drawRightString(ML + PW, y - 6 * mm, ref)
    infos = [
        ("OF", d.get("of_numero")), ("Dossier", d.get("dossier")),
        ("Client", d.get("client")), ("Machine", d.get("machine")),
        ("Délai", _date_fr(d.get("delai"))),
    ]
    ligne = "   ·   ".join("%s %s" % (k, v) for k, v in infos if v)
    c.setFont("Helvetica", 9.5)
    c.setFillColor(_GRIS)
    c.drawString(ML, y - 11.5 * mm, ligne[:160])
    c.setStrokeColor(_NOIR)
    c.setLineWidth(1.5)
    c.line(ML, y - 14 * mm, ML + PW, y - 14 * mm)
    return y - 16 * mm


def _date_fr(v: Any) -> str:
    s = _txt(v)[:10]
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})$", s)
    return "%s/%s/%s" % (m.group(3), m.group(2), m.group(1)) if m else s


def _n(v: Any) -> str:
    return fnum(v) if v not in (None, "") else ""


def _pied(c: canvas.Canvas, page: int, total: int, d: Dict[str, Any]) -> None:
    maintenant = datetime.now(ZoneInfo("Europe/Paris")).strftime("%d/%m/%Y %H:%M")
    c.setFont("Helvetica", 7.5)
    c.setFillColor(_GRIS)
    source = "Fiche %s" % d["fiche_reference"] if d.get("fiche_reference") else "Sans fiche technique"
    c.drawString(ML, MB - 6 * mm, "%s · imprimée le %s" % (source, maintenant))
    c.drawRightString(ML + PW, MB - 6 * mm, "Page %d/%d" % (page, total))


def _bloc_infos(c: canvas.Canvas, d: Dict[str, Any], y: float) -> float:
    hc = 15 * mm
    g = 2 * mm

    # Bobine
    y = _titre_section(c, y, "Bobine")
    w4 = (PW - 3 * g) / 4
    mandrin_detail = ("longueur %s" % d["mandrin_longueur"]) if d.get("mandrin_longueur") else ""
    cases = [
        ("Mandrin", d.get("mandrin") or "", mandrin_detail, True),
        ("Nombre de fronts", _n(d.get("fronts")), "", True),
        ("Étiquettes / bobine", _n(d.get("etiq_bobine")), "", True),
        ("Enroulement", d.get("enroulement") or "", "", False),
    ]
    for i, (lib, val, det, fort) in enumerate(cases):
        _case(c, ML + i * (w4 + g), y, w4, hc, lib, val, det, fort)
    y -= hc + g
    cases = [
        ("Longueur module", d.get("module_longueur") or "", "", False),
        ("Largeur module", d.get("module_largeur") or "", "", False),
        ("Étiquette", d.get("etiquette") or "", "", False),
        ("Diamètre extérieur", d.get("dia_ext") or "", "", False),
    ]
    for i, (lib, val, det, fort) in enumerate(cases):
        _case(c, ML + i * (w4 + g), y, w4, hc, lib, val, det, fort)
    y -= hc + 4 * mm

    # Carton et palette
    y = _titre_section(c, y, "Carton et palette")
    w3 = (PW - 2 * g) / 3
    bob_det = ""
    if d.get("bob_sol") and d.get("bob_etages"):
        bob_det = "%s au sol × %s étages" % (_n(d["bob_sol"]), _n(d["bob_etages"]))
    cart_det = ""
    if d.get("cart_couche") and d.get("cart_etages"):
        cart_det = "%s par étage × %s étages" % (_n(d["cart_couche"]), _n(d["cart_etages"]))
    cases = [
        ("Bobines / carton", _n(d.get("bob_carton")), bob_det, True),
        ("Cartons / palette", _n(d.get("cart_palette")), cart_det, True),
        ("Étages palette", _n(d.get("cart_etages")), "", True),
    ]
    for i, (lib, val, det, fort) in enumerate(cases):
        _case(c, ML + i * (w3 + g), y, w3, hc, lib, val, det, fort)
    y -= hc + g
    cases = [
        ("Type de palette", d.get("palette_type") or "", "", False),
        ("Carton", d.get("carton") or "", "", False),
        ("Hauteur max palette", d.get("hauteur_max") or "", "", False),
    ]
    for i, (lib, val, det, fort) in enumerate(cases):
        _case(c, ML + i * (w3 + g), y, w3, hc, lib, val, det, fort)
    y -= hc + g

    # Particularités
    textes = list(d.get("particularites") or [])
    if d.get("cales_sachets"):
        textes.append("Cales / sachets : %s" % d["cales_sachets"])
    lignes: List[str] = []
    for t in textes:
        lignes.extend(_couper(c, t, "Helvetica-Bold", 11, PW - 4.4 * mm))
    lignes = lignes[:6] or ["Aucune"]
    hp = 6 * mm + len(lignes) * 5 * mm
    c.setStrokeColor(_NOIR)
    c.setLineWidth(1.2)
    c.rect(ML, y - hp, PW, hp, stroke=1, fill=0)
    c.setFillColor(_GRIS)
    c.setFont("Helvetica", 7.5)
    c.drawString(ML + 2.2 * mm, y - 4 * mm, "PARTICULARITÉS")
    c.setFillColor(_NOIR if textes else _FILET)
    c.setFont("Helvetica-Bold", 11)
    for i, l in enumerate(lignes):
        c.drawString(ML + 2.2 * mm, y - 9 * mm - i * 5 * mm, l)
    y -= hp + 4 * mm

    if d.get("avertissement"):
        c.setFillColor(_NOIR)
        c.setFont("Helvetica-Oblique", 8)
        for i, l in enumerate(_couper(c, d["avertissement"], "Helvetica-Oblique", 8, PW)[:2]):
            c.drawString(ML, y - 3 * mm - i * 3.6 * mm, l)
        y -= 9 * mm
    return y


_COLS = [  # (libellé, largeur relative)
    ("Palette", 0.09), ("Cartons", 0.10), ("Bobines", 0.11), ("Faite", 0.08),
    ("Heure", 0.10), ("Initiales", 0.10), ("Commentaire", 0.42),
]
HL = 8.5 * mm  # hauteur de ligne : de quoi écrire à la main


def _entete_grille(c: canvas.Canvas, y: float) -> float:
    c.setFillColor(_GRIS_CLAIR)
    c.setStrokeColor(_NOIR)
    c.setLineWidth(0.8)
    c.rect(ML, y - 6.5 * mm, PW, 6.5 * mm, stroke=1, fill=1)
    c.setFillColor(_NOIR)
    c.setFont("Helvetica-Bold", 8.5)
    x = ML
    for lib, part in _COLS:
        c.drawString(x + 1.8 * mm, y - 4.5 * mm, lib)
        x += PW * part
    return y - 6.5 * mm


def _ligne_grille(c: canvas.Canvas, y: float, p: Optional[Dict[str, Any]], numero: Optional[int]) -> float:
    c.setStrokeColor(_NOIR)
    c.setLineWidth(0.6)
    c.rect(ML, y - HL, PW, HL, stroke=1, fill=0)
    x = ML
    for i, (_lib, part) in enumerate(_COLS):
        if i:
            c.line(x, y, x, y - HL)
        w = PW * part
        base = y - HL / 2 - 1.6 * mm
        if i == 0 and numero:
            c.setFont("Helvetica-Bold", 12)
            c.setFillColor(_NOIR)
            c.drawString(x + 1.8 * mm, base, str(numero))
        elif i == 1 and p and p.get("cartons"):
            c.setFont("Helvetica", 11)
            c.setFillColor(_NOIR)
            c.drawString(x + 1.8 * mm, base, _n(p["cartons"]))
        elif i == 2 and p and p.get("bobines"):
            c.setFont("Helvetica", 11)
            c.setFillColor(_NOIR)
            c.drawString(x + 1.8 * mm, base, _n(p["bobines"]))
        elif i == 3:
            s = 5 * mm
            c.setLineWidth(1)
            c.rect(x + (w - s) / 2, y - (HL + s) / 2, s, s, stroke=1, fill=0)
            c.setLineWidth(0.6)
        x += w
    return y - HL


def _resume_quantites(d: Dict[str, Any]) -> str:
    parts = []
    if d.get("qte_etiquettes"):
        parts.append("%s étiquettes" % _n(d["qte_etiquettes"]))
    if d.get("qte_bobines"):
        parts.append("%s bobines" % _n(d["qte_bobines"]))
    if d.get("nb_cartons"):
        parts.append("%s cartons" % _n(d["nb_cartons"]))
    if d.get("nb_palettes"):
        parts.append("%s palette%s prévue%s" % (_n(d["nb_palettes"]),
                                               "s" if d["nb_palettes"] > 1 else "",
                                               "s" if d["nb_palettes"] > 1 else ""))
    return " · ".join(parts)


def generer_pdf(d: Dict[str, Any]) -> bytes:
    """PDF A4 : infos de conditionnement puis grille de suivi des palettes."""
    palettes = list(d.get("palettes") or [])
    bas_commentaire = 30 * mm

    def lignes_pour(place: int) -> List[tuple]:
        """Palettes prévues, puis lignes vierges jusqu'au bas de la page
        (au moins LIGNES_EN_PLUS quand l'OF a donné des palettes)."""
        out: List[tuple] = [(p, p["numero"]) for p in palettes]
        mini = LIGNES_EN_PLUS if palettes else 1
        extra = max(mini, place - len(palettes)) if place - len(palettes) >= 0 else mini
        for k in range(extra):
            out.append((None, (len(palettes) + k + 1) if palettes else None))
        return out

    # Première passe pour compter les pages, seconde pour dessiner.
    def dessiner(c: canvas.Canvas, total: int) -> int:
        page = 1
        y = _entete(c, d)
        y = _bloc_infos(c, d, y)
        y = _titre_section(c, y, "Suivi des palettes")
        resume = _resume_quantites(d)
        if resume:
            c.setFillColor(_GRIS)
            c.setFont("Helvetica", 9)
            c.drawString(ML, y - 3 * mm, resume)
            y -= 5 * mm
        y = _entete_grille(c, y)
        place = int((y - MB - bas_commentaire - 4 * mm) // HL)
        for p, num in lignes_pour(place):
            if y - HL < MB:
                _pied(c, page, total, d)
                c.showPage()
                page += 1
                y = _entete(c, d, suite=True)
                y = _entete_grille(c, y)
            y = _ligne_grille(c, y, p, num)
        # Commentaire général
        if y - bas_commentaire < MB:
            _pied(c, page, total, d)
            c.showPage()
            page += 1
            y = _entete(c, d, suite=True)
        y -= 4 * mm
        h = y - MB  # jusqu'au bas de la page
        c.setStrokeColor(_NOIR)
        c.setLineWidth(1.2)
        c.rect(ML, y - h, PW, h, stroke=1, fill=0)
        c.setFillColor(_GRIS)
        c.setFont("Helvetica", 7.5)
        c.drawString(ML + 2.2 * mm, y - 4 * mm, "COMMENTAIRE GÉNÉRAL · SIGNATURE")
        c.setStrokeColor(_FILET)
        c.setLineWidth(0.4)
        ly = y - 12 * mm
        while ly > y - h + 3 * mm:
            c.line(ML + 2.2 * mm, ly, ML + PW - 2.2 * mm, ly)
            ly -= 7 * mm
        _pied(c, page, total, d)
        c.showPage()
        return page

    essai = canvas.Canvas(BytesIO(), pagesize=A4)
    total = dessiner(essai, 0)
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    ref = d.get("reference") or ""
    c.setTitle("Feuille aide conducteur %s" % ref)
    dessiner(c, total)
    c.save()
    return buf.getvalue()


def nom_fichier(d: Dict[str, Any]) -> str:
    base = d.get("of_numero") or d.get("reference") or "feuille"
    return "aide_conducteur_%s.pdf" % re.sub(r"[^\w\-]+", "_", str(base))
