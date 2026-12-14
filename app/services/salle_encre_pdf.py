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
# Le plan de la salle, comme à l'écran et comme on la voit en entrant : les
# rangées côte à côte (ordre du plan, de gauche à droite), dans chaque rangée
# les étagères empilées de l'avant (en bas, côté porte) vers le fond, et dans
# chaque étagère ses niveaux, niv. 1 en bas. Chaque niveau est une case : son
# nom, « Aucun pot » à cocher, deux lignes « encre / pots ». Rien n'est
# prérempli : on compte ce qu'on voit. Dernière page : les encres connues.
LIGNES_PAR_NIVEAU = 2


def generer_feuille(etat: Dict[str, Any]) -> bytes:
    """`etat` : la réponse de `salle_encre.etat_salle` (étagères, encres, poids d'un pot)."""
    from reportlab.lib.pagesizes import A3
    from reportlab.pdfgen import canvas as rl_canvas

    # Impression : noir franc et gris soutenus, rien de pâle qui disparaît au photocopieur.
    NOIR = colors.black
    GRIS = colors.HexColor("#555555")  # hex-ok (PDF)
    TRAIT = colors.HexColor("#8a8a8a")  # hex-ok (PDF)
    BANDE = colors.HexColor("#d9d9d9")  # hex-ok (PDF)

    salle = etat["salle"]["libelle"]
    titre_doc = f"Feuille de comptage — {salle}"

    # Rangées dans l'ordre du plan (écran : de gauche à droite).
    rangees: List[Dict[str, Any]] = []
    for et in etat["etageres"]:
        r = next((x for x in rangees if x["ordre"] == et.get("rangee_ordre") and x["nom"] == et["rangee"]), None)
        if r is None:
            r = {"ordre": et.get("rangee_ordre") or 0, "nom": et["rangee"], "ets": []}
            rangees.append(r)
        r["ets"].append(et)
    rangees.sort(key=lambda r: r["ordre"])
    for r in rangees:
        r["ets"].sort(key=lambda e: (e["position"], e["code"]))

    m = 10 * mm
    H_TETE, H_REPERE, H_RANGEE, GAP, ALLEE = 18 * mm, 6 * mm, 7 * mm, 4 * mm, 7 * mm

    def mise_en_page(taille):
        L, H = taille
        n_r = max(len(rangees), 1)
        larg = (L - 2 * m - 2 * mm - (n_r - 1) * ALLEE) / n_r
        dispo = H - 2 * m - H_TETE - 2 * H_REPERE - H_RANGEE
        h_niv = min((dispo - (len(r["ets"]) - 1) * GAP) / max(sum(int(e["niveaux"]) for e in r["ets"]), 1)
                    for r in rangees) if rangees else 20 * mm
        return L, H, larg, min(h_niv, 26 * mm)

    # A4 tant qu'une case reste assez grande pour écrire, sinon A3.
    L, H, larg, h_niv = mise_en_page(A4)
    if h_niv < 14 * mm or larg < 48 * mm:
        L, H, larg, h_niv = mise_en_page(A3)

    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=(L, H))
    c.setTitle(titre_doc)
    page = [0]

    def entete(titre: str) -> float:
        page[0] += 1
        c.setFillColor(NOIR)
        c.setFont("Helvetica-Bold", 14)
        c.drawString(m, H - m - 5 * mm, titre)
        c.setFillColor(NOIR)
        x = m
        for lib, l_ in (("Date", 55 * mm), ("Compté par", 85 * mm)):
            c.setFont("Helvetica", 9)
            c.drawString(x, H - m - 13 * mm, lib)
            c.setStrokeColor(NOIR)
            c.setLineWidth(0.6)
            c.line(x + c.stringWidth(lib, "Helvetica", 9) + 2 * mm, H - m - 13.5 * mm, x + l_, H - m - 13.5 * mm)
            x += l_ + 8 * mm
        c.setFillColor(GRIS)
        c.setFont("Helvetica", 7.5)
        c.drawString(m, 5 * mm, titre_doc)
        c.drawRightString(L - m, 5 * mm, f"Page {page[0]}")
        return H - m - H_TETE

    def case_vide(x: float, y: float, cote: float) -> None:
        c.setStrokeColor(NOIR)
        c.setLineWidth(1)
        c.setFillColor(colors.white)
        c.rect(x, y, cote, cote, stroke=1, fill=1)

    def niveau(x: float, yh: float, et: Dict[str, Any], niv: int) -> None:
        """Une case de niveau, haut à `yh`."""
        bande = min(6 * mm, h_niv * 0.32)
        c.setFillColor(BANDE)
        c.rect(x, yh - bande, larg, bande, stroke=0, fill=1)
        c.setFillColor(NOIR)
        c.setFont("Helvetica-Bold", 8.5)
        yt = yh - bande / 2 - 1.1 * mm
        c.drawString(x + 2 * mm, yt, f"{et['code']} · niv. {niv}")
        c.setFont("Helvetica", 7.5)
        lib = "Aucun pot"
        xa = x + larg - 2 * mm - c.stringWidth(lib, "Helvetica", 7.5)
        c.drawString(xa, yt, lib)
        cote = min(3.4 * mm, bande - 1.6 * mm)
        case_vide(xa - cote - 1.4 * mm, yh - bande / 2 - cote / 2, cote)
        # Lignes d'écriture : encre … | pots.
        pas = (h_niv - bande) / LIGNES_PAR_NIVEAU
        x_pots = x + larg - 13 * mm
        c.setStrokeColor(TRAIT)
        c.setLineWidth(0.8)
        for j in range(1, LIGNES_PAR_NIVEAU + 1):
            yl = yh - bande - j * pas + 1.6 * mm
            c.line(x + 2 * mm, yl, x_pots - 2 * mm, yl)
            c.line(x_pots, yl, x + larg - 2 * mm, yl)
        c.setStrokeColor(NOIR)
        c.setLineWidth(0.7)
        c.line(x_pots - 1 * mm, yh - bande, x_pots - 1 * mm, yh - h_niv)
        c.setFillColor(GRIS)
        c.setFont("Helvetica", 6.5)
        c.drawString(x + 2 * mm, yh - bande - 2.4 * mm, "encre")
        c.drawString(x_pots, yh - bande - 2.4 * mm, "pots")

    # ── Le plan ─────────────────────────────────────────────────────
    haut = entete(titre_doc)
    bas = m
    # Murs de la salle, fond en haut, devant (porte) en bas.
    c.setStrokeColor(NOIR)
    c.setLineWidth(2)
    c.roundRect(m - 1 * mm, bas, L - 2 * m + 2 * mm, haut - bas, 2 * mm, stroke=1, fill=0)
    c.setFillColor(NOIR)
    c.setFont("Helvetica-Bold", 9)
    c.drawCentredString(L / 2, haut - 4.2 * mm, "FOND")
    c.drawCentredString(L / 2, bas + 2 * mm, "DEVANT")
    y_rangee = haut - H_REPERE
    y_sol = bas + H_REPERE
    for ri, r in enumerate(rangees):
        x = m + 1 * mm + ri * (larg + ALLEE)
        c.setFillColor(NOIR)
        c.setFont("Helvetica-Bold", 12)
        c.drawCentredString(x + larg / 2, y_rangee - 5 * mm, f"Rangée {r['nom']}")
        # De l'avant (en bas) vers le fond.
        y = y_sol
        for et in r["ets"]:
            n = int(et["niveaux"])
            h_et = n * h_niv
            for k in range(n):              # niv. 1 en bas
                niveau(x, y + (k + 1) * h_niv, et, k + 1)
            c.setStrokeColor(NOIR)
            c.setLineWidth(1)
            for k in range(1, n):
                c.line(x, y + k * h_niv, x + larg, y + k * h_niv)
            c.setStrokeColor(NOIR)
            c.setLineWidth(1.8)
            c.rect(x, y, larg, h_et, stroke=1, fill=0)
            y += h_et + GAP
    c.showPage()

    # ── Dernière page : encres connues ──────────────────────────────
    encres = sorted(etat.get("encres") or [], key=lambda x: (x.get("reference") or "", x.get("designation") or ""))
    if encres:
        haut = entete("Encres connues")
        c.setFont("Helvetica", 8)
        c.setFillColor(GRIS)
        c.drawString(m, haut, "Pour écrire le bon nom. Une encre absente de la liste se note quand même.")
        pas = 4.6 * mm
        par_page = max(1, int((haut - 6 * mm - 12 * mm) // pas))
        for k, e in enumerate(encres):
            if k and k % par_page == 0:
                c.showPage()
                haut = entete("Encres connues (suite)") + 6 * mm
            y = haut - 6 * mm - (k % par_page) * pas
            c.setFillColor(NOIR)
            c.setFont("Helvetica-Bold", 8.5)
            c.drawString(m, y, str(e.get("reference") or ""))
            c.setFont("Helvetica", 8.5)
            c.setFillColor(NOIR)
            c.drawString(m + 22 * mm, y, str(e.get("designation") or "")[:95])
        c.showPage()

    c.save()
    return buf.getvalue()
