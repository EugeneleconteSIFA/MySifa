"""
Exports Excel des heures : récapitulatif du mois et fiche individuelle.

La fiche reprend la feuille papier de l'atelier : A4 portrait, une page, un
onglet par salarié. Les cellules préremplies se corrigent à la main ; tous les
totaux sont des formules. Heures en centièmes (1,50 = 1h30).
"""
from __future__ import annotations

import io
import re
import zipfile
from datetime import date, timedelta
from typing import Any, Dict, List, Tuple

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.services.rh_heures import hhmm

MOIS_FR = ["", "Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet",
           "Août", "Septembre", "Octobre", "Novembre", "Décembre"]
JOURS_FR = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."]

# Rubriques d'absence de la fiche : (libellé, code du motif, abrégé écrit dans la grille).
RUBRIQUES = (
    ("Congé payé", "CP", "CP"),
    ("Congé sans solde", "sans_solde", "CSS"),
    ("Absence maladie", "maladie", "MAL"),
    ("Absence injustifiée", "absence_injustifiee", "INJ"),
    ("Congé enfant malade", "enfant_malade", "ENF"),
)
PATERNITE = ("Congé paternité", "paternite", "PAT")
_ABREGES = {code: ab for _, code, ab in RUBRIQUES + (PATERNITE,)}

NOTA = "Nota : le visa du chef d'atelier est obligatoire pour l'enregistrement des heures supplémentaires"

_FIN = Side(style="thin", color="000000")
_CADRE = Border(left=_FIN, right=_FIN, top=_FIN, bottom=_FIN)
_GRIS = PatternFill("solid", fgColor="BFBFBF")
_GRIS_CLAIR = PatternFill("solid", fgColor="E7E6E6")
_CENTRE = Alignment(horizontal="center", vertical="center")
_GAUCHE = Alignment(horizontal="left", vertical="center")
_NB_J = 'General" j";;'
_NB_H = '0.00" h";;'
_NB = "0.00;-0.00;;@"


def _h(m: int) -> float:
    return round(m / 60, 4)


def _pct(v: float) -> str:
    return f"{v:g}".replace(".", ",") + " %"


def _octets(wb: Workbook) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _avec_resultats(contenu: bytes, resultats: List[Dict[str, float]]) -> bytes:
    """Inscrit le résultat à côté de chaque formule.

    openpyxl n'écrit que la formule : l'aperçu d'un téléphone et le mode protégé
    d'Excel afficheraient 0 jusqu'au premier recalcul. `resultats` : une table
    {cellule: valeur} par onglet, dans l'ordre.
    """
    sortie = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(contenu)) as src, \
            zipfile.ZipFile(sortie, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            data = src.read(info.filename)
            m = re.fullmatch(r"xl/worksheets/sheet(\d+)\.xml", info.filename)
            if m:
                vals = resultats[int(m[1]) - 1]
                data = re.sub(
                    r'(<c r="([A-Z]+\d+)"[^>]*><f>[^<]*</f>)<v\s*/>|(<c r="([A-Z]+\d+)"[^>]*><f>[^<]*</f>)<v></v>',
                    lambda x: f"{x[1] or x[3]}<v>{round(vals.get(x[2] or x[4], 0), 6):g}</v>",
                    data.decode("utf-8")).encode("utf-8")
            dst.writestr(info, data)
    return sortie.getvalue()


def _texte_absence(j) -> str:
    """Abrégé écrit dans la case du jour ; « ½ CP » pour une demi-journée."""
    out = []
    for a in j.absences:
        ab = _ABREGES.get(a.code, a.libelle or a.code)
        out.append(f"½ {ab}" if a.part < 1 else ab)
    return " + ".join(out)


def _titre_onglet(wb: Workbook, nom: str) -> str:
    base = re.sub(r"[\[\]:*?/\\']", " ", nom).strip()[:28] or "Salarié"
    titre, n = base, 2
    while titre in wb.sheetnames:
        titre, n = f"{base} {n}", n + 1
    return titre


# ── Fiche individuelle ───────────────────────────────────────────

def _fiche(ws, s: Dict[str, Any], mois: Dict[str, Any]) -> Dict[str, float]:
    """Remplit l'onglet et rend le résultat de chaque formule."""
    r, du, au = mois["reglages"], mois["du"], mois["au"]
    for col, larg in zip("ABCDEFG", (2, 15, 15, 15, 9, 24, 17)):
        ws.column_dimensions[col].width = larg
    normal, gras = Font(name="Calibri", size=11), Font(name="Calibri", size=11, bold=True)

    def ecrire(ref, val=None, *, police=normal, cadre=True, pos=_CENTRE, fond=None, fmt=None):
        c = ws[ref]
        c.value, c.font, c.alignment = val, police, pos
        if cadre:
            c.border = _CADRE
        if fond:
            c.fill = fond
        if fmt:
            c.number_format = fmt
        return c

    # En-tête
    ecrire("B2", "Date :", cadre=False, pos=_GAUCHE)
    ecrire("C2", au, fmt="dd/mm/yyyy")
    ecrire("B4", "Mois :", cadre=False, pos=_GAUCHE)
    ecrire("C4", MOIS_FR[mois["mois"]].upper())
    ecrire("E2", "Salarié", police=gras, cadre=False)
    ecrire("F1", "Nom", pos=_GAUCHE)
    ecrire("G1", "Prénom", pos=_GAUCHE)
    ecrire("F2", s["nom"], pos=_GAUCHE)
    ecrire("G2", s["prenom"].upper(), pos=_GAUCHE)
    ecrire("E4", "Signature", cadre=False)
    ws.merge_cells("F4:F5")
    for ref in ("F4", "F5"):
        ws[ref].border = _CADRE
    ecrire("F6", "Visa Responsable", cadre=False, pos=_GAUCHE)
    ecrire("F7")
    ws.merge_cells("B6:C6")
    ecrire("B6", "Heures supplémentaires", cadre=False, pos=_GAUCHE)

    # Grille
    for ref, t in (("B8", "Jours"), ("C8", "HS semaine"), ("D8", "HS samedi")):
        ecrire(ref, t, police=gras)
    calc: Dict[str, float] = {}

    def somme(col, a, b):
        return sum(v for n in range(a, b + 1) if isinstance(v := ws[f"{col}{n}"].value, (int, float)))
    par_jour = {j.jour: j for sem in s["semaines"] for j in sem.jours}
    ligne = premiere = 9
    debut_sem = ligne
    comptees: List[int] = []

    def hs(j, weekend):
        return _h(j.hs) if j.hs and (j.jour.weekday() >= 5) == weekend else None

    # Jours du mois précédent d'une semaine à cheval : leurs heures comptent ici.
    if du.weekday():
        avant = [par_jour[du - timedelta(days=k)] for k in range(du.weekday(), 0, -1)]
        a, b = avant[0].jour, avant[-1].jour
        lib = f"Report {a:%d/%m}" if a == b else f"Report {a:%d}-{b:%d/%m}"
        total = sum(j.hs for j in avant)
        ecrire(f"B{ligne}", lib)
        ecrire(f"C{ligne}", _h(total) if total else None, fmt=_NB)
        ecrire(f"D{ligne}")
        ligne += 1
    j, constantes = du, {}
    while j <= au:
        x = par_jour[j]
        fond = _GRIS if j.weekday() >= 5 else None
        ecrire(f"B{ligne}", j.day, fond=fond)
        texte, h_sem, h_sam = _texte_absence(x), hs(x, False), hs(x, True)
        if texte and h_sem:             # demi-journée d'absence ET heures sup : les heures priment
            for a in x.absences:
                constantes[a.code] = constantes.get(a.code, 0) + a.part
            texte = ""
        elif not texte and x.ferie and not h_sem and j.weekday() < 5:
            texte = "Férié"
        ecrire(f"C{ligne}", texte or h_sem, fond=fond, fmt=_NB)
        ecrire(f"D{ligne}", h_sam, fond=fond, fmt=_NB)
        ligne += 1
        if j.weekday() == 6 or j == au:
            compte = j.weekday() == 6
            num = j.isocalendar()[1]
            ecrire(f"B{ligne}", f"SEMAINE {num}", police=gras, fond=_GRIS_CLAIR)
            for col in "CD":
                ecrire(f"{col}{ligne}", f"=SUM({col}{debut_sem}:{col}{ligne - 1})",
                       police=gras, fond=_GRIS_CLAIR, fmt=_NB)
                calc[f"{col}{ligne}"] = somme(col, debut_sem, ligne - 1)
            if compte:
                comptees.append(ligne)
            else:
                ecrire(f"E{ligne}", "mois suivant", cadre=False, police=Font(name="Calibri", size=8, italic=True))
            ligne += 1
            debut_sem = ligne
        j += timedelta(days=1)
    derniere = ligne - 1
    ecrire(f"B{ligne}", "Total HS", police=gras, pos=_GAUCHE)
    for col in "CD":
        ecrire(f"{col}{ligne}", "=" + "+".join(f"{col}{n}" for n in comptees), police=gras, fmt=_NB)
        calc[f"{col}{ligne}"] = sum(calc[f"{col}{n}"] for n in comptees)
    fin_grille = ligne

    # Tableau de droite
    textes = [ws[f"C{n}"].value for n in range(premiere, derniere + 1)]

    def compter(code, abrege):
        z = f"$C${premiere}:$C${derniere}"
        f = f'=COUNTIF({z},"{abrege}")+0.5*COUNTIF({z},"½ {abrege}")'
        k = constantes.get(code)
        return f + (f"+{k:g}" if k else "")

    tranche = _h(max(0, r.seuil2_min - r.seuil1_min))
    total_sem = [f"(C{n}+D{n})" for n in comptees]
    lignes = [(lib, compter(code, ab), _NB_J) for lib, code, ab in RUBRIQUES]
    lignes += [
        (f"HS à {_pct(r.taux1_pct)} à payer", "=" + "+".join(f"MIN({t},{tranche:g})" for t in total_sem), _NB_H),
        (f"HS à {_pct(r.taux2_pct)} à payer", "=" + "+".join(f"MAX({t}-{tranche:g},0)" for t in total_sem), _NB_H),
        ("HS nuit à payer", _h(s["totaux"]["nuit"]) or None, _NB_H),
        (PATERNITE[0], compter(PATERNITE[1], PATERNITE[2]), _NB_J),
        ("Heure de présence MTT", None, _NB_H),
    ]
    for k, (lib, val, fmt) in enumerate(lignes):
        ecrire(f"F{14 + k}", lib, pos=_GAUCHE)
        ecrire(f"G{14 + k}", val, fmt=fmt)
    for k, (_, code, ab) in list(enumerate(RUBRIQUES)) + [(len(RUBRIQUES) + 3, PATERNITE)]:
        calc[f"G{14 + k}"] = textes.count(ab) + 0.5 * textes.count(f"½ {ab}") + constantes.get(code, 0)
    totaux = [calc[f"C{n}"] + calc[f"D{n}"] for n in comptees]
    calc[f"G{14 + len(RUBRIQUES)}"] = sum(min(t, tranche) for t in totaux)
    calc[f"G{15 + len(RUBRIQUES)}"] = sum(max(t - tranche, 0) for t in totaux)
    ecrire(f"F{14 + len(lignes)}", "Heures en centièmes : 1,50 = 1h30", cadre=False, pos=_GAUCHE,
           police=Font(name="Calibri", size=8, italic=True))
    ecrire(f"B{fin_grille + 2}", NOTA, cadre=False, pos=_GAUCHE, police=Font(name="Calibri", size=10))

    for n in range(1, fin_grille + 3):
        ws.row_dimensions[n].height = 16.5
    ws.row_dimensions[4].height = 20
    ws.row_dimensions[5].height = 20
    ws.sheet_view.showGridLines = False
    ws.page_setup.orientation, ws.page_setup.paperSize = "portrait", 9
    ws.page_setup.fitToWidth = ws.page_setup.fitToHeight = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_margins.left = ws.page_margins.right = 0.5
    ws.page_margins.top = ws.page_margins.bottom = 0.5
    ws.print_options.horizontalCentered = True
    ws.print_area = f"A1:G{fin_grille + 2}"
    return calc


def fiches_classeur(mois: Dict[str, Any]) -> Tuple[Workbook, List[Dict[str, float]]]:
    """Classeur des fiches et résultat des formules, onglet par onglet (sert aussi au PDF)."""
    wb = Workbook()
    wb.remove(wb.active)
    wb.calculation.fullCalcOnLoad = True
    resultats = [
        _fiche(wb.create_sheet(_titre_onglet(wb, f"{s['nom']} {s['prenom']}")), s, mois)
        for s in sorted(mois["salaries"], key=lambda x: (x["nom"], x["prenom"]))]
    return wb, resultats


def fiches_xlsx(mois: Dict[str, Any]) -> bytes:
    wb, resultats = fiches_classeur(mois)
    return _avec_resultats(_octets(wb), resultats)


# ── Récapitulatif ────────────────────────────────────────────────

def _tableau(ws, titres: List[str], lignes: List[list], largeurs: List[int]) -> None:
    ws.append(titres)
    for c in ws[1]:
        c.font, c.fill, c.border = Font(bold=True), _GRIS_CLAIR, _CADRE
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for l in lignes:
        ws.append(l)
    for rang in ws.iter_rows(min_row=2, max_row=ws.max_row):
        for c in rang:
            c.border = _CADRE
            if isinstance(c.value, float):
                c.number_format = "0.00"
            elif isinstance(c.value, date):
                c.number_format = "dd/mm/yyyy"
    for i, larg in enumerate(largeurs, 1):
        ws.column_dimensions[get_column_letter(i)].width = larg
    ws.row_dimensions[1].height = 32
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = ws.dimensions
    ws.page_setup.orientation, ws.page_setup.paperSize = "landscape", 9
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True


def recap_xlsx(mois: Dict[str, Any], libelles_motifs: Dict[str, str]) -> bytes:
    r = mois["reglages"]
    salaries = sorted(mois["salaries"], key=lambda x: (x["nom"], x["prenom"]))
    autres = sorted({c for s in salaries for c in s["totaux"]["absences"]} - {"CP", "maladie"})
    nuit = "Nuit (h)" + ("" if r.taux_nuit_pct is None else f" à {_pct(r.taux_nuit_pct)}")
    if r.taux_nuit_pct is None:
        nuit += " — taux à saisir"
    wb = Workbook()
    ws = wb.active
    ws.title = f"{MOIS_FR[mois['mois']]} {mois['annee']}"
    lignes = []
    for s in salaries:
        t, rc = s["totaux"], s["recup"]
        lignes.append([s["nom"], s["prenom"], _h(t["travail"]), _h(t["hs1"]), _h(t["hs2"]), _h(t["nuit"]),
                       _h(rc["du"]), _h(rc["fait"]), _h(rc["solde"]),
                       t["absences"].get("CP", 0), t["absences"].get("maladie", 0)]
                      + [t["absences"].get(c, 0) for c in autres] + [t["a_verifier"]])
    _tableau(ws, ["Nom", "Prénom", "Heures travaillées", f"Heures sup à {_pct(r.taux1_pct)}",
                  f"Heures sup à {_pct(r.taux2_pct)}", nuit, "Récup due (h)", "Récup faite (h)",
                  "Solde récup (h)", "CP (j)", "Maladie (j)"]
             + [f"{libelles_motifs.get(c, c)} (j)" for c in autres] + ["Jours à vérifier"],
             lignes, [20, 16] + [13] * (10 + len(autres)))

    det = wb.create_sheet("Détail")
    lignes = []
    for s in salaries:
        for sem in s["semaines"]:
            if sem.mois != (mois["annee"], mois["mois"]):
                continue
            for j in sem.jours:
                if not (j.travail or j.absences or j.motifs or j.ferie):
                    continue
                lignes.append([s["nom"], s["prenom"], sem.numero, j.jour, JOURS_FR[j.jour.weekday()],
                               hhmm(j.debut), hhmm(j.fin), j.pause if j.travail else None, _h(j.travail),
                               _h(j.hs), _h(j.nuit), _h(j.recup), _texte_absence(j) or j.ferie,
                               "oui" if j.a_verifier else "", " ; ".join(j.motifs)])
    _tableau(det, ["Nom", "Prénom", "Semaine", "Date", "Jour", "Arrivée retenue", "Départ retenu", "Pause (min)",
                   "Heures", "Heures sup", "Nuit", "Récup", "Absence", "À vérifier", "Motif"],
             lignes, [18, 14, 9, 12, 7, 10, 10, 9, 9, 9, 9, 9, 16, 10, 60])
    return _octets(wb)
