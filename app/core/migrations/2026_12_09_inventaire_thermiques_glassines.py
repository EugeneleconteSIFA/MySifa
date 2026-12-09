"""Reprise du comptage manuel des thermiques et glassines du 08/12/2026.

Comptage fait l'après-midi du 08/12 par l'équipe magasin, atelier non compté.
Écarts analysés le 09/12 (voir la note de la session) :

- réceptions RVGI supprimées puis ressaisies dans l'ERP et gardées en double
  par MySifa : 5942/1 (glassine 470, lif 29052) et 5994/1 (Eco 470, lif
  29054). La quantité de 6081/1 (lif 29782) a été baissée dans l'ERP de
  289 180 à 270 980 m après l'intégration ;
- compteur de la Cohésio 1 bloqué à 8 388 608 depuis le 03/12 : déstockages
  faux ;
- réceptions KP460 entrées en bobines physiques de 8 150 m dans un stock tenu
  en équivalents de 12 000 m.

Le comptage les absorbe toutes. Pour chaque matière × laize comptée, le stock
devient : quantité comptée + mouvements postérieurs au comptage. Est
« postérieur » un mouvement créé après le 08/12 14 h, SAUF le déstockage d'un
dossier dont la production a commencé avant le 09/12 : ses bobines étaient à
l'atelier, donc hors comptage (SNV Stock 1153/0009, 0010, 0024, 9932919 —
déstockés le 09/12 pour une production du 07–08/12). Le calcul se fait au
moment où la migration passe : ce qui bouge entre-temps est conservé.

Les réceptions en double sont sorties de l'historique d'intégration SANS
mouvement de stock (le comptage les a déjà retirées) ; sans cela, le
rapprochement de la synchro les retirerait une seconde fois. La réception
velin 5639/5 (lif 29215), hors comptage, reste au rapprochement, qui fera la
sortie.

Laissés tels quels, à trancher sur le terrain : KAM20 (bobines de 10 000 ou
16 000 m), Kanzan KL 49 (absent de MySifa), Itasa 58 g 570 (peut-être les
mêmes bobines que le KAS2 570).

Quantités en bobines équivalentes : mètres comptés ÷ mètres de la fiche.
"""

from __future__ import annotations

import sqlite3

NOM = "inventaire_thermiques_glassines_2026_12_08"
DEPEND = ["reception_rvgi_annulee"]

AUTEUR = "Reprise inventaire 08/12/2026"
DATE_COMPTAGE = "2026-12-08T17:00:00"
DEPUIS = "2026-12-08T14:00:00"
DEBUT_POSTERIEUR = "2026-12-09"

# (matiere_id, référence attendue) — la reprise ne vaut que pour la base SIFA.
FICHES = {
    31: "70gsm TOP Thermal",
    32: "70g Eco Thermal",
    34: "95gsm TOP Thermal",
    50: "TOP Thermal 105gsm",
    53: "60gsm glassine jaune siliconné",
    56: "60gsm KAS2",
    98: "Thermique Protégé 45-57 g/m²",
}

# matiere_id, laize mm, mètres comptés, détail du comptage
COMPTAGE = [
    (32, 440, 144000, "12 × 12 000"),
    (32, 470, 300000, "25 × 12 000"),
    (32, 510, 348000, "29 × 12 000"),
    (32, 530, 799900, "63 × 12 050 + 5 KP460 × 8 150 (bobines de 2 000 m = complexes)"),
    (32, 570, 473200, "34 × 12 000 + 8 KP460 × 8 150"),
    (31, 470, 336000, "28 × 12 000"),
    (31, 510, 291600, "24 × 12 150"),
    (31, 530, 108000, "9 × 12 000 (bobines de 2 000 m = complexes)"),
    (31, 570, 348000, "29 × 12 000"),
    (34, 470, 74250, "15 × 4 950 Lecta"),
    (50, 510, 0, "rien en laize 510 (le 105 g est compté en 480, fiche Thermique Protégé 105)"),
    (53, 333, 0, "rien compté"),
    (53, 440, 270000, "15 × 18 000"),
    (53, 470, 522000, "29 × 18 000"),
    (53, 510, 612000, "34 × 18 000"),
    (53, 530, 702000, "39 × 18 000"),
    (53, 570, 576000, "32 × 18 000"),
    (56, 470, 176000, "11 × 16 000"),
    (56, 570, 32000, "2 × 16 000"),
    (98, 510, 30000, "3 × 10 000 KLS 44B"),
]

# Fiche sans longueur de bobine : le stock KAS2 mélangeait des bobines
# physiques et des équivalents de 16 000 m. Toutes les bobines comptées font
# 16 000 m.
ML_FICHE = {56: 16000.0}

DOUBLONS_RVGI = (29052, 29054)
MODIF_RVGI = (29782, 289180.0, 270980.0)


def _base_sifa(conn) -> bool:
    for mid, ref in FICHES.items():
        r = conn.execute("SELECT reference FROM matieres_premieres WHERE id=?", (mid,)).fetchone()
        if not r or (r[0] or "").strip() != ref:
            return False
    return True


def _laize_id(conn, mm):
    r = conn.execute(
        "SELECT id FROM mp_laizes WHERE ABS(valeur_mm - ?) < 0.5 ORDER BY id LIMIT 1", (mm,)
    ).fetchone()
    return int(r[0]) if r else None


def _effet_posterieur(conn, matiere_id, laize_id) -> float:
    r = conn.execute(
        """SELECT COALESCE(SUM(m.quantite_apres - m.quantite_avant), 0)
             FROM mp_mouvements m
            WHERE m.matiere_id = ? AND m.laize_id = ? AND m.created_at > ?
              AND NOT (m.no_dossier IS NOT NULL AND m.no_dossier <> ''
                       AND (SELECT MIN(p.date_operation) FROM production_data p
                             WHERE p.no_dossier = m.no_dossier) < ?)""",
        (matiere_id, laize_id, DEPUIS, DEBUT_POSTERIEUR),
    ).fetchone()
    return float(r[0] or 0)


def _sortir_doublons(conn) -> int:
    n = 0
    for lif_id in DOUBLONS_RVGI:
        i = conn.execute("SELECT * FROM erp_reception_integree WHERE lif_id=?", (lif_id,)).fetchone()
        if i is None:
            continue
        i = dict(i)
        rid = i.get("reception_id")
        if rid and conn.execute("SELECT 1 FROM stock_reception_items WHERE reception_id=?",
                                (rid,)).fetchone():
            print(f"[MySifa] migration {NOM} : réception {lif_id} scannée entre-temps — laissée au rapprochement.")
            continue
        conn.execute(
            "INSERT INTO erp_reception_annulee (lif_id, matiere_id, laize_id, quantite, unite, "
            " regime, integre_at, integre_par, mouvement_id, annule_at, annule_par) "
            "VALUES (?,?,?,?,?,?,?,?,NULL,strftime('%Y-%m-%dT%H:%M:%S','now','localtime'),?)",
            (lif_id, i.get("matiere_id"), i.get("laize_id"), i.get("quantite"), i.get("unite"),
             i.get("regime"), i.get("integre_at"), i.get("integre_par"),
             AUTEUR + " — supprimée dans RVGI, stock repris par le comptage"))
        if rid:
            conn.execute("DELETE FROM stock_receptions WHERE id=? AND COALESCE(nb_bobines, 0) = 0",
                         (rid,))
        conn.execute("DELETE FROM erp_reception_integree WHERE lif_id=?", (lif_id,))
        n += 1
    lif_id, avant, apres = MODIF_RVGI
    i = conn.execute("SELECT qte_rvgi, quantite, reception_id FROM erp_reception_integree "
                     "WHERE lif_id=?", (lif_id,)).fetchone()
    if i and i[0] and abs(float(i[0]) - avant) < 0.5:
        nouvelle = round(float(i[1]) * apres / avant, 4)
        conn.execute("UPDATE erp_reception_integree SET qte_rvgi=?, quantite=? WHERE lif_id=?",
                     (apres, nouvelle, lif_id))
        if i[2]:
            conn.execute("UPDATE stock_receptions SET rvgi_qte_attendue=? WHERE id=?",
                         (nouvelle, i[2]))
        n += 1
    return n


def _ecrire_stock(conn, matiere_id, laize_id, quantite):
    conn.execute(
        """INSERT INTO mp_stock_laize (matiere_id, laize_id, quantite, updated_at, updated_by_name)
           VALUES (?,?,?,strftime('%Y-%m-%dT%H:%M:%S','now','localtime'),?)
           ON CONFLICT(matiere_id, laize_id) DO UPDATE SET
             quantite=excluded.quantite, updated_at=excluded.updated_at,
             updated_by_name=excluded.updated_by_name""",
        (matiere_id, laize_id, quantite, AUTEUR))
    total = conn.execute("SELECT COALESCE(SUM(quantite), 0) FROM mp_stock_laize WHERE matiere_id=?",
                         (matiere_id,)).fetchone()[0]
    conn.execute(
        """INSERT OR REPLACE INTO mp_stock(matiere_id, quantite, updated_at, updated_by_name)
           VALUES (?,?,strftime('%Y-%m-%dT%H:%M:%S','now','localtime'),?)""",
        (matiere_id, float(total or 0), AUTEUR))


def appliquer(conn: sqlite3.Connection) -> None:
    for t in ("matieres_premieres", "mp_stock_laize", "mp_mouvements", "inventaires_matieres",
              "erp_reception_integree", "erp_reception_annulee", "production_data"):
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                            (t,)).fetchone():
            print(f"[MySifa] migration {NOM} : table {t} absente — reprise ignorée.")
            return
    if not _base_sifa(conn):
        print(f"[MySifa] migration {NOM} : base sans les fiches SIFA — reprise ignorée.")
        return

    rvgi = _sortir_doublons(conn)

    for mid, ml in ML_FICHE.items():
        conn.execute("UPDATE matieres_premieres SET metres_lineaires_par_bobine=? "
                     "WHERE id=? AND COALESCE(metres_lineaires_par_bobine, 0) = 0", (ml, mid))

    faites, ignorees = 0, []
    for mid, mm, metres, detail in COMPTAGE:
        lz = _laize_id(conn, mm)
        ml = conn.execute("SELECT metres_lineaires_par_bobine FROM matieres_premieres WHERE id=?",
                          (mid,)).fetchone()[0]
        if lz is None or not ml:
            ignorees.append(f"{mid}/{mm} (laize ou longueur de bobine inconnue)")
            continue
        if conn.execute(
                "SELECT 1 FROM inventaires_matieres WHERE matiere_id=? AND laize_id=? "
                "AND date_validation >= ?", (mid, lz, DEBUT_POSTERIEUR)).fetchone():
            ignorees.append(f"{mid}/{mm} (recompté dans MyStock depuis)")
            continue
        conn.execute("INSERT OR IGNORE INTO mp_matiere_laizes (matiere_id, laize_id) VALUES (?, ?)",
                     (mid, lz))
        r = conn.execute("SELECT quantite FROM mp_stock_laize WHERE matiere_id=? AND laize_id=?",
                         (mid, lz)).fetchone()
        avant = float(r[0]) if r and r[0] is not None else 0.0
        comptee = round(metres / float(ml), 6)
        apres = max(0.0, round(comptee + _effet_posterieur(conn, mid, lz), 6))
        ecart = round(apres - avant, 6)
        sign = "+" if ecart > 0 else ""
        m_txt = f"{metres:,.0f}".replace(",", " ")
        note = (f"Inventaire du 08/12/2026 — écart : {sign}{ecart:.3f} bobine | "
                f"Comptage manuel {m_txt} m ({detail}), atelier non compté. "
                f"Absorbe les réceptions RVGI en double et les déstockages faux "
                f"de la Cohésio 1 depuis le 03/12.")
        if abs(ecart) > 1e-9:
            _ecrire_stock(conn, mid, lz, apres)
        cur = conn.execute(
            """INSERT INTO mp_mouvements (matiere_id, type_mouvement, quantite, quantite_avant,
                   quantite_apres, note, created_by, created_by_name, laize_id)
               VALUES (?,?,?,?,?,?,NULL,?,?)""",
            (mid, "ajustement", abs(ecart), avant, apres, note, AUTEUR, lz))
        conn.execute(
            """INSERT INTO inventaires_matieres (matiere_id, laize_id, quantite_avant,
                   quantite_comptee, ecart, commentaire, operateur_email, operateur_nom,
                   date_validation, mouvement_id)
               VALUES (?,?,?,?,?,?,NULL,?,?,?)""",
            (mid, lz, avant, apres, ecart,
             f"Comptage manuel du 08/12/2026 : {detail}", AUTEUR, DATE_COMPTAGE, cur.lastrowid))
        faites += 1

    conn.commit()
    print(f"[MySifa] migration {NOM} : {faites} ligne(s) de stock recalée(s), "
          f"{rvgi} réception(s) RVGI corrigée(s)"
          + (f", ignorées : {', '.join(ignorees)}" if ignorees else "") + ".")
