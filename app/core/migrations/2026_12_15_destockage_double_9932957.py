"""Rend au stock le déstockage compté trois fois du dossier 9932957 (15/12/2026).

9932957 (Cohésio 2, laize 530) avait trois lignes planning sous le même
numéro. Les saisies étant rattachées au numéro, chaque ligne a déstocké le
cumul du dossier au moment de sa clôture : 18 432 m, puis 31 458 m, puis
38 481 m d'Eco 70 et de glassine 530 — 88 371 m sortis pour 38 481 m produits
(somme des trois segments du compteur). Adhésif, mandrins, cartons et palettes
ont suivi le même cumul. L'inventaire du 14/12 a retrouvé l'excédent.

On garde la ligne qui porte le plus grand cumul (le métrage complet) et l'on
contre-passe, ligne par ligne, tout ce que les autres ont sorti : une entrée de
retour rattachée à la même ligne planning, pour que son net retombe à zéro et
que la relecture du déstockage le voie. Jamais de suppression de mouvement.

Rejouable : une ligne dont le net est déjà nul n'est pas reprise. Sans effet
sur une base qui n'a pas ce dossier. Le garde-fou qui empêche la récidive est
dans `_deduire_sorti_ailleurs` (besoins_matieres.py).
"""

from __future__ import annotations

import sqlite3

NOM = "destockage_double_9932957"
DOSSIER = "9932957"
AUTEUR = "Correction double déstockage (15/12/2026)"


def _net_par_ligne(conn) -> dict:
    """{planning_entry_id: {(matiere_id, laize_id): net}}"""
    out: dict = {}
    for m in conn.execute(
        """SELECT planning_entry_id, matiere_id, laize_id, type_mouvement, quantite
             FROM mp_mouvements
            WHERE no_dossier = ? AND planning_entry_id IS NOT NULL
            ORDER BY id""",
        (DOSSIER,),
    ).fetchall():
        pe = int(m[0])
        cle = (int(m[1]), int(m[2]) if m[2] is not None else None)
        q = float(m[4] or 0)
        d = out.setdefault(pe, {})
        d[cle] = d.get(cle, 0.0) + (q if m[3] == "sortie" else -q)
    return out


def _rendre(conn, pe_id: int, matiere_id: int, laize_id, quantite: float) -> None:
    if laize_id is not None:
        r = conn.execute("SELECT quantite FROM mp_stock_laize WHERE matiere_id=? AND laize_id=?",
                         (matiere_id, laize_id)).fetchone()
    else:
        r = conn.execute("SELECT quantite FROM mp_stock WHERE matiere_id=?",
                         (matiere_id,)).fetchone()
    avant = float(r[0]) if r and r[0] is not None else 0.0
    apres = round(avant + quantite, 6)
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
           VALUES (?, 'entree', ?, ?, ?, ?, strftime('%Y-%m-%dT%H:%M:%S','now','localtime'),
                   NULL, ?, ?, ?, ?)""",
        (matiere_id, quantite, avant, apres,
         "%s — déjà sorti par une autre ligne planning du dossier %s" % (AUTEUR, DOSSIER),
         AUTEUR, laize_id, pe_id, DOSSIER))


def appliquer(conn: sqlite3.Connection) -> None:
    for t in ("mp_mouvements", "mp_stock", "mp_stock_laize", "planning_entries"):
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                            (t,)).fetchone():
            print(f"[MySifa] migration {NOM} : table {t} absente — ignorée.")
            return
    nets = _net_par_ligne(conn)
    if len(nets) < 2:
        return
    # La ligne gardée : celle qui a sorti le plus, toutes matières laizées
    # confondues (c'est elle qui porte le cumul complet du dossier).
    def poids(pe):
        return sum(q for (mid, lid), q in nets[pe].items() if lid is not None)
    garde = max(nets, key=poids)
    n = 0
    for pe_id, par_cle in nets.items():
        if pe_id == garde:
            continue
        rendus = 0
        for (mid, lid), q in par_cle.items():
            if q > 1e-6:
                _rendre(conn, pe_id, mid, lid, round(q, 6))
                rendus += 1
        n += rendus
        if rendus:
            conn.execute(
                "UPDATE planning_entries SET destockage='reserve', destockage_reserve=? "
                "WHERE id=? AND reference=?",
                ("déstockage rendu : la ligne #%d porte la sortie du dossier %s"
                 % (garde, DOSSIER), pe_id, DOSSIER))
    conn.commit()
    if n:
        print(f"[MySifa] migration {NOM} : {n} sortie(s) rendue(s), ligne {garde} gardée.")
