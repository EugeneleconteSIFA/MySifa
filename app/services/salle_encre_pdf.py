"""Salle d'encre : PDF d'un inventaire (14/12/2026).

Deux parties : la liste des emplacements, étagère par étagère et niveau par
niveau, avec les pots comptés à chacun ; puis les écarts avec RVGI, encre par
encre. Pour un inventaire clos, le stock RVGI est celui figé à la clôture :
le PDF dit la même chose le jour même et six mois plus tard.
"""

from __future__ import annotations

import io
from typing import Any, Dict, List
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

# Charte MySifa en clair (thème light), comme valorisation_pdf.
_TEXT = colors.HexColor("#0f172a")
_MUTED = colors.HexColor("#64748b")
_BORDER = colors.HexColor("#e2e8f0")
_BG = colors.HexColor("#f1f5f9")
_ACCENT = colors.HexColor("#0891b2")
_DANGER = colors.HexColor("#dc2626")
_OK = colors.HexColor("#16a34a")

_P = ParagraphStyle("se", fontName="Helvetica", fontSize=9, leading=11.5, textColor=_TEXT)
_PM = ParagraphStyle("sem", parent=_P, textColor=_MUTED, fontSize=8, leading=10)
_PB = ParagraphStyle("seb", parent=_P, fontName="Helvetica-Bold")
_TITRE = ParagraphStyle("set", parent=_P, fontName="Helvetica-Bold", fontSize=18, leading=22)
_NEG = ParagraphStyle("sen", parent=_PB, textColor=_DANGER)
_POS = ParagraphStyle("sep", parent=_PB, textColor=_OK)
_H2 = ParagraphStyle("seh", parent=_P, fontName="Helvetica-Bold", fontSize=12.5, leading=16, spaceBefore=8, spaceAfter=4)


def _n(v: float, dec: int = 1) -> str:
    s = f"{v:,.{dec}f}".replace(",", " ").replace(".", ",")
    if dec and s.endswith("," + "0" * dec):
        s = s[: -(dec + 1)]
    return s


def _kg(v: float) -> str:
    return _n(v) + " kg"


def _date(iso: str) -> str:
    iso = (iso or "")[:10]
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if len(iso) == 10 else iso


def emplacements(etageres: List[Dict[str, Any]], lignes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Tous les emplacements de la salle, dans l'ordre du plan, avec leurs lignes.

    Ordre : rangée par son nom (A, B, C), étagère de l'avant vers le fond,
    niveau du bas vers le haut.
    Même ordre que la liste de l'écran (`stock_salle_encre.js`).
    """
    par: Dict[tuple, List[Dict[str, Any]]] = {}
    for li in lignes:
        par.setdefault((li["etagere_id"], int(li["niveau"])), []).append(li)
    out = []
    for et in sorted(etageres, key=lambda e: (str(e["rangee"]).lower(), e["position"], e["code"])):
        for niv in range(1, int(et["niveaux"]) + 1):
            ls = par.get((et["id"], niv), [])
            out.append({
                "etagere_id": et["id"], "code": et["code"], "rangee": et["rangee"], "niveau": niv,
                "lignes": ls,
                "pots": sum(float(l["nb_pots"]) for l in ls),
                "kg": round(sum(float(l["kg"]) for l in ls), 3),
            })
    return out


def generer(etat: Dict[str, Any]) -> bytes:
    """`etat` : la réponse de `salle_encre.etat_salle` pour l'inventaire voulu."""
    inv = etat["inventaire"]
    noms = {e["id"]: e for e in etat["encres"]}
    buf = io.BytesIO()
    titre_doc = f"Inventaire {etat['salle']['libelle']} du {_date(inv['date_comptage'])}"
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm, title=titre_doc)
    larg = A4[0] - 28 * mm
    els: List[Any] = []

    statut = "Clos" + (f" le {_date(inv['clos_le'])}" if inv.get("clos_le") else "") \
        + (f" par {inv['clos_par']}" if inv.get("clos_par") else "") if inv["statut"] == "clos" else "En cours"
    els.append(Paragraph(escape(titre_doc), _TITRE))
    els.append(Paragraph(escape(
        f"{statut} · ouvert par {inv.get('ouvert_par') or '—'} · "
        f"stock RVGI {'à la clôture' if inv['statut'] == 'clos' else 'au moment de l’export'}"), _PM))
    els.append(Spacer(1, 4 * mm))

    recap = inv["recap"]
    tot = lambda k: sum(r[k] for r in recap)
    empl = emplacements(etat["etageres"], inv["lignes"])
    occupes = [e for e in empl if e["lignes"]]
    tuiles = [
        ("Emplacements comptés", f"{len(occupes)} / {len(empl)}"),
        ("Pots", _n(sum(e["pots"] for e in empl), 0)),
        ("Compté", _kg(tot("compte_kg"))),
        ("Stock RVGI", _kg(tot("stock_rvgi_kg"))),
        ("Écart", ("+" if tot("ecart_kg") > 0 else "") + _kg(tot("ecart_kg"))),
    ]
    t = Table([[Paragraph(escape(a), _PM) for a, _ in tuiles],
               [Paragraph(escape(b), _PB) for _, b in tuiles]], colWidths=[larg / 5] * 5)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), _BG), ("BOX", (0, 0), (-1, -1), 0.6, _BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.6, colors.white),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    els.append(t)

    # ── Emplacements ─────────────────────────────────────────────────
    els.append(Paragraph("Emplacements", _H2))
    cols = [28 * mm, larg - 28 * mm - 14 * mm - 17 * mm - 19 * mm - 38 * mm, 14 * mm, 17 * mm, 19 * mm, 38 * mm]
    tete = Table([[Paragraph(x, _PM) for x in ("Emplacement", "Encre", "Pots", "kg / pot", "Total", "Commentaire")]],
                 colWidths=cols)
    tete.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.8, _MUTED),
                              ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]))
    els.append(tete)
    rangee = None
    for e in empl:
        if e["rangee"] != rangee:
            rangee = e["rangee"]
            els.append(Paragraph(escape("Rangée " + str(rangee)), _PB))
            els.append(Spacer(1, 1 * mm))
        lib = f"{e['code']} · niv. {e['niveau']}"
        rows = []
        if not e["lignes"]:
            rows = [[Paragraph(escape(lib), _PB), Paragraph("Rien compté", _PM), "", "", "", ""]]
        else:
            for k, li in enumerate(e["lignes"]):
                en = noms.get(li["matiere_id"]) or {}
                des = escape(en.get("designation") or f"Encre {li['matiere_id']}")
                ref = escape(en.get("reference") or "")
                rows.append([
                    Paragraph(escape(lib), _PB) if k == 0 else "",
                    Paragraph(des + (f"<br/><font size=7 color='#64748b'>{ref}</font>" if ref else ""), _P),
                    Paragraph(_n(float(li["nb_pots"]), 0), _P),
                    Paragraph(_n(float(li["kg_par_pot"]), 2), _P),
                    Paragraph(_kg(float(li["kg"])), _P),
                    Paragraph(escape(li.get("commentaire") or ""), _PM),
                ])
        tb = Table(rows, colWidths=cols)
        tb.setStyle(TableStyle([
            ("LINEBELOW", (0, -1), (-1, -1), 0.5, _BORDER),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
            ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ]))
        els.append(KeepTogether(tb))

    # ── Écarts avec RVGI ─────────────────────────────────────────────
    els.append(Paragraph("Écarts avec RVGI", _H2))
    els.append(Paragraph("RVGI fait foi : les écarts confirmés se corrigent dans RVGI.", _PM))
    els.append(Spacer(1, 2 * mm))
    rows = [[Paragraph(x, _PM) for x in ("Encre", "Emplacements", "Pots", "Compté", "RVGI", "Écart")]]
    lignes_ecart = [r for r in recap if abs(r["ecart_kg"]) > 0.001 or r["compte_kg"] > 0]
    for i, r in enumerate(lignes_ecart, start=1):
        rows.append([
            Paragraph(escape(r["designation"]) + f"<br/><font size=7 color='#64748b'>{escape(r['reference'] or '')}</font>", _P),
            Paragraph(escape(", ".join(r["emplacements"]) or "—"), _PM),
            Paragraph(_n(r["pots"], 0) if r["pots"] else "—", _P),
            Paragraph(_kg(r["compte_kg"]), _P),
            Paragraph(_kg(r["stock_rvgi_kg"]), _P),
            Paragraph(("+" if r["ecart_kg"] > 0 else "") + _kg(r["ecart_kg"]),
                      _NEG if r["ecart_kg"] < -0.001 else _POS if r["ecart_kg"] > 0.001 else _PB),
        ])
    if len(rows) == 1:
        rows.append([Paragraph("Aucune encre comptée ni attendue.", _PM), "", "", "", "", ""])
    tb = Table(rows, colWidths=[larg - 40 * mm - 12 * mm - 3 * 20 * mm, 40 * mm, 12 * mm, 20 * mm, 20 * mm, 20 * mm],
               repeatRows=1)
    tb.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, -1), 0.5, _BORDER), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
    ]))
    els.append(tb)
    def _pied(canvas, d):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(_MUTED)
        canvas.drawString(14 * mm, 8 * mm, titre_doc)
        canvas.drawRightString(A4[0] - 14 * mm, 8 * mm, f"Page {d.page}")
        canvas.restoreState()

    doc.build(els, onFirstPage=_pied, onLaterPages=_pied)
    return buf.getvalue()


# ── Feuille de comptage vierge (inventaire à la main) ──────────────────
# Vue en plan : une page par rangée, les étagères côte à côte (de l'avant vers
# le fond), leurs niveaux empilés comme dans la salle (niv. 1 en bas). Chaque
# niveau est une case : quelques lignes « encre / pots » et « Aucun pot » à
# cocher. Dernière page : les encres connues, pour écrire le bon nom. Rien
# n'est prérempli : on compte ce qu'on voit.
LIGNES_PAR_NIVEAU = 2


def generer_feuille(etat: Dict[str, Any]) -> bytes:
    """`etat` : la réponse de `salle_encre.etat_salle` (étagères, encres, poids d'un pot)."""
    from reportlab.lib.pagesizes import landscape
    from reportlab.pdfgen import canvas as rl_canvas

    buf = io.BytesIO()
    L, H = landscape(A4)
    m = 12 * mm
    salle = etat["salle"]["libelle"]
    titre_doc = f"Feuille de comptage — {salle}"
    c = rl_canvas.Canvas(buf, pagesize=(L, H))
    c.setTitle(titre_doc)
    kg = _n(float(etat.get("kg_par_pot") or 0), 2)
    page = [0]

    def entete(sous_titre: str) -> float:
        page[0] += 1
        c.setFillColor(_TEXT)
        c.setFont("Helvetica-Bold", 15)
        c.drawString(m, H - m - 5 * mm, sous_titre)
        c.setFont("Helvetica", 9)
        c.setFillColor(_MUTED)
        c.drawString(m + c.stringWidth(sous_titre, "Helvetica-Bold", 15) + 3 * mm, H - m - 5 * mm,
                     "Feuille de comptage · " + salle)
        c.setFont("Helvetica", 8)
        c.setFillColor(_MUTED)
        c.drawString(m, H - m - 10 * mm,
                     f"Dans chaque case : l'encre et son nombre de pots de {kg} kg (pot entamé : 0,5). "
                     "Rien sur le niveau : cochez « Aucun pot ».")
        # Date et compteur, à remplir, à droite de la ligne de titre.
        x = L - m - 128 * mm
        for lib, larg in (("Date", 45 * mm), ("Compté par", 75 * mm)):
            c.setFont("Helvetica", 9)
            c.setFillColor(_MUTED)
            c.drawString(x, H - m - 5 * mm, lib)
            c.setStrokeColor(_MUTED)
            c.setLineWidth(0.6)
            c.line(x + c.stringWidth(lib, "Helvetica", 9) + 2 * mm, H - m - 5.5 * mm, x + larg, H - m - 5.5 * mm)
            x += larg + 8 * mm
        c.setFont("Helvetica", 7.5)
        c.drawString(m, 7 * mm, titre_doc)
        c.drawRightString(L - m, 7 * mm, f"Page {page[0]}")
        return H - m - 15 * mm

    def case_vide(x: float, y: float) -> None:
        c.setStrokeColor(_TEXT)
        c.setLineWidth(0.9)
        c.setFillColor(colors.white)
        c.rect(x, y, 3.6 * mm, 3.6 * mm, stroke=1, fill=1)

    # Rangées dans l'ordre du plan, étagères de l'avant vers le fond.
    rangees: Dict[Any, List[Dict[str, Any]]] = {}
    for et in sorted(etat["etageres"], key=lambda e: (str(e["rangee"]).lower(), e["position"], e["code"])):
        rangees.setdefault(et["rangee"], []).append(et)

    for rangee, ets in rangees.items():
        haut = entete(f"Rangée {rangee}")
        bas = 12 * mm
        n_et = len(ets)
        gouttiere = 6 * mm
        larg_et = (L - 2 * m - gouttiere * (n_et - 1)) / max(n_et, 1)
        niv_max = max(int(e["niveaux"]) for e in ets)
        h_titre = 8 * mm
        h_niv = (haut - bas - h_titre) / max(niv_max, 1)
        for k, et in enumerate(ets):
            x = m + k * (larg_et + gouttiere)
            # Titre de l'étagère.
            c.setFillColor(_TEXT)
            c.setFont("Helvetica-Bold", 12)
            c.drawString(x, haut - 5.5 * mm, et["code"])
            if int(et["position"]) == 1:
                c.setFont("Helvetica", 8)
                c.setFillColor(_MUTED)
                c.drawString(x + c.stringWidth(et["code"], "Helvetica-Bold", 12) + 2.5 * mm, haut - 5.5 * mm, "devant")
            # Montants de l'étagère, puis un niveau par case (niv. 1 en bas).
            y0 = haut - h_titre
            c.setStrokeColor(_MUTED)
            c.setLineWidth(1.4)
            c.rect(x, y0 - h_niv * niv_max, larg_et, h_niv * niv_max, stroke=1, fill=0)
            for niv in range(niv_max, 0, -1):
                yh = y0 - (niv_max - niv) * h_niv
                yb = yh - h_niv
                if niv > int(et["niveaux"]):
                    c.setFillColor(_BG)
                    c.rect(x, yb, larg_et, h_niv, stroke=0, fill=1)
                    continue
                c.setStrokeColor(_MUTED)
                c.setLineWidth(1.4)
                c.line(x, yb, x + larg_et, yb)
                # Bandeau du niveau.
                c.setFillColor(_BG)
                c.rect(x + 0.7, yh - 6 * mm, larg_et - 1.4, 6 * mm - 0.7, stroke=0, fill=1)
                c.setFillColor(_TEXT)
                c.setFont("Helvetica-Bold", 9)
                c.drawString(x + 2.5 * mm, yh - 4.2 * mm, f"{et['code']} · niv. {niv}")
                c.setFont("Helvetica", 8)
                lib = "Aucun pot"
                xa = x + larg_et - 2.5 * mm - c.stringWidth(lib, "Helvetica", 8)
                c.drawString(xa, yh - 4.2 * mm, lib)
                case_vide(xa - 5.2 * mm, yh - 4.8 * mm)
                # Lignes d'écriture : encre … | pots.
                zone_h = h_niv - 6 * mm
                pas = zone_h / (LIGNES_PAR_NIVEAU + 0.3)
                x_pots = x + larg_et - 16 * mm
                c.setStrokeColor(_BORDER)
                c.setLineWidth(0.6)
                for j in range(1, LIGNES_PAR_NIVEAU + 1):
                    yl = yh - 6 * mm - j * pas
                    c.line(x + 2.5 * mm, yl, x_pots - 2 * mm, yl)
                    c.line(x_pots, yl, x + larg_et - 2.5 * mm, yl)
                c.setFillColor(_MUTED)
                c.setFont("Helvetica", 6.5)
                c.drawString(x + 2.5 * mm, yh - 6 * mm - 2.6 * mm, "encre")
                c.drawString(x_pots, yh - 6 * mm - 2.6 * mm, "pots")
        c.showPage()

    # ── Dernière page : encres connues ──────────────────────────────
    encres = sorted(etat.get("encres") or [], key=lambda x: (x.get("reference") or "", x.get("designation") or ""))
    if encres:
        haut = entete("Encres connues")
        c.setFont("Helvetica", 8)
        c.setFillColor(_MUTED)
        c.drawString(m, haut, "Pour écrire le bon nom. Une encre absente de la liste se note quand même.")
        n_col = 2
        larg_col = (L - 2 * m) / n_col
        par_col = max(1, int((haut - 6 * mm - 14 * mm) // (4.6 * mm)))
        pos = 0
        for e in encres:
            col, rang = divmod(pos, par_col)
            if col >= n_col:
                c.showPage()
                haut = entete("Encres connues (suite)") + 6 * mm
                pos, col, rang = 0, 0, 0
            pos += 1
            x = m + col * larg_col
            y = haut - 6 * mm - rang * 4.6 * mm
            c.setFillColor(_TEXT)
            c.setFont("Helvetica-Bold", 8.5)
            c.drawString(x, y, str(e.get("reference") or ""))
            c.setFont("Helvetica", 8.5)
            c.setFillColor(_MUTED)
            c.drawString(x + 20 * mm, y, str(e.get("designation") or "")[:70])
        c.showPage()

    c.save()
    return buf.getvalue()
