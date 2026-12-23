"""
Fiches d'heures en PDF : un seul fichier, une page A4 par salarié.

La page est dessinée à partir de l'onglet Excel de `rh_heures_xlsx` : même
grille, mêmes textes, mêmes totaux. Une modification de la fiche Excel se
retrouve donc dans le PDF sans rien changer ici.
"""
from __future__ import annotations

import io
from datetime import date
from typing import Any, Dict

from openpyxl.utils import get_column_letter
from reportlab.lib.colors import HexColor, black
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from app.services.rh_heures_xlsx import MOIS_FR, fiches_classeur

_MARGE = 36
_RETRAIT = 3


def _texte(val: Any, fmt: str) -> str:
    """Valeur telle qu'Excel l'affiche avec les formats de la fiche."""
    if val is None:
        return ""
    if isinstance(val, date):
        return f"{val:%d/%m/%Y}"
    if isinstance(val, (int, float)):
        if fmt == "General":
            return f"{val:g}".replace(".", ",")
        if round(val, 2) == 0:
            return ""
        if fmt.startswith("General"):
            return f"{val:g} j".replace(".", ",")
        return f"{val:.2f}".replace(".", ",") + (" h" if '" h"' in fmt else "")
    return str(val)


def _page(c: canvas.Canvas, ws, calc: Dict[str, float]) -> None:
    nb_col, nb_lig = 7, ws.max_row
    # Largeur Excel (caractères) → points ; hauteurs déjà en points.
    larg = [(ws.column_dimensions[get_column_letter(k)].width * 7 + 5) * 0.75 for k in range(1, nb_col + 1)]
    haut = [ws.row_dimensions[n].height or 15 for n in range(1, nb_lig + 1)]
    ech = min(1, (A4[0] - 2 * _MARGE) / sum(larg), (A4[1] - 2 * _MARGE) / sum(haut))
    c.translate((A4[0] - sum(larg) * ech) / 2, A4[1] - _MARGE)
    c.scale(ech, ech)
    c.setLineWidth(0.6)
    xs = [sum(larg[:k]) for k in range(nb_col + 1)]
    ys = [-sum(haut[:k]) for k in range(nb_lig + 1)]
    fusions = {(m.min_row, m.min_col): (m.max_row, m.max_col) for m in ws.merged_cells.ranges}
    couvertes = {(n, k) for m in ws.merged_cells.ranges for n, k in m.cells} - set(fusions)

    cellules = []
    for n in range(1, nb_lig + 1):
        for k in range(1, nb_col + 1):
            if (n, k) in couvertes:
                continue
            n2, k2 = fusions.get((n, k), (n, k))
            cellules.append((ws.cell(n, k), xs[k - 1], ys[n2], xs[k2] - xs[k - 1], ys[n - 1] - ys[n2]))
    for x, gauche, bas, l, h in cellules:
        fond = x.fill.fill_type == "solid"
        cadre = bool(x.border.left and x.border.left.style)
        if fond:
            c.setFillColor(HexColor("#" + x.fill.fgColor.rgb[-6:]))
        if fond or cadre:
            c.rect(gauche, bas, l, h, stroke=int(cadre), fill=int(fond))
    c.setFillColor(black)
    for x, gauche, bas, l, h in cellules:
        t = _texte(calc.get(x.coordinate, x.value), x.number_format)
        if not t:
            continue
        police = "Helvetica-Bold" if x.font.b else "Helvetica-Oblique" if x.font.i else "Helvetica"
        taille = x.font.sz - 1
        if x.border.left and x.border.left.style:      # hors cadre, le texte déborde comme dans Excel
            taille = min(taille, taille * (l - 2 * _RETRAIT) / stringWidth(t, police, taille))
        c.setFont(police, taille)
        y = bas + h / 2 - taille * 0.35
        if x.alignment.horizontal == "left":
            c.drawString(gauche + _RETRAIT, y, t)
        else:
            c.drawCentredString(gauche + l / 2, y, t)


def fiches_pdf(mois: Dict[str, Any]) -> bytes:
    wb, resultats = fiches_classeur(mois)
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"Fiches d'heures — {MOIS_FR[mois['mois']]} {mois['annee']}")
    for ws, calc in zip(wb.worksheets, resultats):
        c.bookmarkPage(ws.title)
        c.addOutlineEntry(ws.title, ws.title)
        _page(c, ws, calc)
        c.showPage()
    c.save()
    return buf.getvalue()
