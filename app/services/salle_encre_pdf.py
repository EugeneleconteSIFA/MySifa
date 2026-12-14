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
