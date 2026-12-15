"""Reprend les déstockages manquants ou faux relevés par les scans bobines (15/12/2026).

Croisement des bobines scannées au poste (`fab_matieres_utilisees`) avec les
sorties de stock, après l'inventaire du 14/12 :

- Dossiers terminés après le comptage du 08/12, scannés, jamais déstockés
  (aucune fiche avec matière support, ou dossier sans OF importé) :
    · 1153/0004 - 20/11/26 (#771, Cohésio 1) : Eco 70 + glassine en 470,
      41 837 m au compteur (deux tronçons, 11/12) ;
    · Solde marché 718-1+M787 (#864, Cohésio 1) : Eco 70 + glassine en 440,
      22 272 m au compteur (14/12) ;
    · 9932980 L13, L15, L16, L17, L18 (#835, #837-#840) : couché 80 en 510.
      La ligne L14 (#836) a été déstockée à la main le 14/12, « vérifié » :
      ses sorties servent de modèle, ramenées au métrage de chaque ligne.
  Pour #771 et #864 seuls le frontal et la glassine sont sortis — ce que les
  scans et le comptage attestent. Le dossier passe en réserve, motif à
  l'appui : l'adhésif et le conditionnement restent à vérifier à l'écran.
- Mauvaise laize : 9933032 (#804) a scanné de l'Eco 530 et déstocké en 440.
  Les sorties Eco et glassine sont rendues en 440 et refaites en 530.

Le dossier est identifié par son id ET sa référence : sur une base qui n'a pas
ces dossiers, rien ne bouge. Rejouable : un dossier qui porte déjà une sortie
de cette reprise, ou qui a été déstocké entre-temps, n'est pas repris.
Jamais de suppression de mouvement.
"""

from __future__ import annotations

import sqlite3

NOM = "reprise_destockage_scans_2026_12"
AUTEUR = "Reprise déstockage scans (15/12/2026)"

ECO, GLASSINE, COUCHE80 = 32, 53, 36
L440, L470, L510, L530 = 15, 3, 4, 5

# (id planning, référence, métrage au compteur, laize)
FRONTAL_GLASSINE = [
    (771, "1153/0004 - 20/11/26", 41837.0, ECO, L470),
    (864, "Solde marché 718-1+M787", 22272.0, ECO, L440),
]
MODELE_9932980 = (836, "9932980 - L14", 8027.0)
LIGNES_9932980 = [
    (835, "9932980 - L13", 8479.0),
    (837, "9932980 - L15", 8140.0),
    (838, "9932980 - L16", 8025.0),
    (839, "9932980 - L17", 8085.0),
    (840, "9932980 - L18", 7774.0),
]
MAUVAISE_LAIZE = (804, "9933032", L440, L530, (ECO, GLASSINE))


def _ecrire(conn, pe_id, no_dossier, matiere_id, laize_id, typ, quantite, note):
    """Mouvement + stock, comme `appliquer_mouvement_mp` (négatif autorisé)."""
    signe = -1.0 if typ == "sortie" else 1.0
    if laize_id is not None:
        r = conn.execute("SELECT quantite FROM mp_stock_laize WHERE matiere_id=? AND laize_id=?",
                         (matiere_id, laize_id)).fetchone()
    else:
        r = conn.execute("SELECT quantite FROM mp_stock WHERE matiere_id=?",
                         (matiere_id,)).fetchone()
    avant = float(r[0]) if r and r[0] is not None else 0.0
    apres = round(avant + signe * quantite, 6)
    if laize_id is not None:
        conn.execute(
            """INSERT INTO mp_stock_laize (matiere_id, laize_id, quantite, updated_at, updated_by_name)
               VALUES (?,?,?,strftime('%Y-%m-%dT%H:%M:%S','now','localtime'),?)
               ON CONFLICT(matiere_id, laize_id) DO UPDATE SET
                 quantite=excluded.quantite, updated_at=excluded.updated_at,
                 updated_by_name=excluded.updated_by_name""",
            (matiere_id, laize_id, apres, AUTEUR))
        total = conn.execute("SELECT COALESCE(SUM(quantite), 0) FROM mp_stock_laize "
                             "WHERE matiere_id=?", (matiere_id,)).fetchone()[0]
        stock_total = float(total or 0)
    else:
        stock_total = apres
    conn.execute(
        """INSERT OR REPLACE INTO mp_stock(matiere_id, quantite, updated_at, updated_by_name)
           VALUES (?,?,strftime('%Y-%m-%dT%H:%M:%S','now','localtime'),?)""",
        (matiere_id, stock_total, AUTEUR))
    conn.execute(
        """INSERT INTO mp_mouvements (matiere_id, type_mouvement, quantite, quantite_avant,
               quantite_apres, note, created_at, created_by, created_by_name, laize_id,
               planning_entry_id, no_dossier)
           VALUES (?, ?, ?, ?, ?, ?, strftime('%Y-%m-%dT%H:%M:%S','now','localtime'),
                   NULL, ?, ?, ?, ?)""",
        (matiere_id, typ, quantite, avant, apres, "%s — %s" % (AUTEUR, note),
         AUTEUR, laize_id, pe_id, no_dossier))


def _dossier(conn, pe_id, reference):
    return conn.execute(
        "SELECT id, COALESCE(destockage, 'todo') AS etat FROM planning_entries "
        "WHERE id=? AND reference=?", (pe_id, reference)).fetchone()


def _a_des_mouvements(conn, pe_id):
    return conn.execute("SELECT 1 FROM mp_mouvements WHERE planning_entry_id=? LIMIT 1",
                        (pe_id,)).fetchone() is not None


def _mlb(conn, matiere_id):
    r = conn.execute("SELECT metres_lineaires_par_bobine FROM matieres_premieres WHERE id=?",
                     (matiere_id,)).fetchone()
    return float(r[0]) if r and r[0] else None


def _marquer(conn, pe_id, etat, motif):
    conn.execute(
        "UPDATE planning_entries SET destockage=?, destockage_at=strftime('%Y-%m-%dT%H:%M:%S',"
        "'now','localtime'), destockage_reserve=?, destockage_par=? WHERE id=?",
        (etat, motif, AUTEUR, pe_id))


def _frontal_glassine(conn) -> int:
    n = 0
    for pe_id, ref, metres, frontal, laize in FRONTAL_GLASSINE:
        d = _dossier(conn, pe_id, ref)
        if not d or d["etat"] != "todo" or _a_des_mouvements(conn, pe_id):
            continue
        for mid in (frontal, GLASSINE):
            mlb = _mlb(conn, mid)
            if not mlb:
                continue
            _ecrire(conn, pe_id, ref, mid, laize, "sortie", round(metres / mlb, 6),
                    "%d m au compteur, bobines scannées au poste" % metres)
        _marquer(conn, pe_id, "reserve",
                 "repris le 15/12/2026 depuis les scans : support et glassine seulement "
                 "(%d m au compteur) — adhésif et conditionnement à vérifier" % metres)
        n += 1
    return n


def _lignes_9932980(conn) -> int:
    pe_mod, ref_mod, m_mod = MODELE_9932980
    if not _dossier(conn, pe_mod, ref_mod):
        return 0
    modele = conn.execute(
        """SELECT matiere_id, laize_id,
                  SUM(CASE WHEN type_mouvement='sortie' THEN quantite ELSE -quantite END) AS net
             FROM mp_mouvements WHERE planning_entry_id=?
            GROUP BY matiere_id, laize_id""", (pe_mod,)).fetchall()
    modele = [(int(r[0]), r[1], float(r[2] or 0)) for r in modele if (r[2] or 0) > 1e-9]
    if not modele:
        return 0
    palette = {mid for (mid,) in conn.execute(
        "SELECT id FROM matieres_premieres WHERE categorie='palette'")}
    n = 0
    for pe_id, ref, metres in LIGNES_9932980:
        d = _dossier(conn, pe_id, ref)
        if not d or d["etat"] != "todo" or _a_des_mouvements(conn, pe_id):
            continue
        ratio = metres / m_mod
        for mid, lid, net in modele:
            # Une palette par dossier, comme le déstockage automatique.
            q = net if mid in palette else round(net * ratio, 6)
            _ecrire(conn, pe_id, ref, mid, lid, "sortie", q,
                    "%d m au compteur, sur le modèle de %s" % (metres, ref_mod))
        _marquer(conn, pe_id, "done", None)
        n += 1
    return n


def _mauvaise_laize(conn) -> int:
    pe_id, ref, faux, juste, matieres = MAUVAISE_LAIZE
    if not _dossier(conn, pe_id, ref):
        return 0
    n = 0
    for mid in matieres:
        net = conn.execute(
            """SELECT COALESCE(SUM(CASE WHEN type_mouvement='sortie' THEN quantite
                                        ELSE -quantite END), 0)
                 FROM mp_mouvements WHERE planning_entry_id=? AND matiere_id=? AND laize_id=?""",
            (pe_id, mid, faux)).fetchone()[0]
        net = round(float(net or 0), 6)
        if net <= 1e-9:
            continue
        _ecrire(conn, pe_id, ref, mid, faux, "entree", net,
                "sorti sur la mauvaise laize, la bobine scannée est en 530")
        _ecrire(conn, pe_id, ref, mid, juste, "sortie", net,
                "laize de la bobine scannée au poste")
        n += 1
    return n


def appliquer(conn: sqlite3.Connection) -> None:
    for t in ("mp_mouvements", "mp_stock", "mp_stock_laize", "planning_entries",
              "matieres_premieres"):
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                            (t,)).fetchone():
            print(f"[MySifa] migration {NOM} : table {t} absente — ignorée.")
            return
    a = _frontal_glassine(conn)
    b = _lignes_9932980(conn)
    c = _mauvaise_laize(conn)
    conn.commit()
    if a or b or c:
        print(f"[MySifa] migration {NOM} : {a + b} dossier(s) déstocké(s), "
              f"{c} matière(s) remise(s) sur la bonne laize.")
