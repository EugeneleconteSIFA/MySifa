"""Salle d'encre : locaux du bâtiment 1, étagères et inventaire des encres.

Plan du site. Le rez-de-chaussée sous le bloc « Bureaux » n'était qu'un seul
rectangle ; les bureaux sont à l'étage. Au sol, de gauche à droite et sur un
quart chacun : atelier technique, salle d'encre, archive et salle info, salle
des mélanges (relevé d'Eugène, 14/12/2026). Le rectangle d'origine n'est
remplacé que s'il n'a pas été retouché dans Paramètres (même géométrie, aucun
auteur de modification).

La salle d'encre est un élément de type `salle` : cliqué dans la vue du
bâtiment, il ouvre le plan de ses étagères. Son `prefixe` (ENC) relie
l'élément à ses étagères (`salle_etageres.salle`).

Étagères : trois rangées de quatre niveaux, A à droite, B au centre, C à
gauche. C : deux étagères de long, A et B : trois. Étagère 1 = devant.
Référentiel modifiable depuis la vue de la salle.

Inventaire. Le stock encre de MySifa est recopié de RVGI (`encres_rvgi`),
qui fait foi : le comptage ne touche pas `mp_stock`. Il est gardé à part, une
ligne par encre × emplacement (étagère + niveau), en pots de `kg_par_pot`
kilos, puis comparé au stock RVGI. À la clôture, le stock RVGI de chaque
encre est figé dans `encre_inventaire_cloture` pour que les écarts restent
lisibles après les mouvements suivants.

`matieres_premieres.contenance_kg` : poids d'un pot de l'encre, proposé à la
saisie suivante.
"""

from __future__ import annotations

NOM = "salle_encre"
DEPEND = ["plan_site_elements", "plan_site_batiments"]

# Rectangle « Bureaux » du seed plan_site_elements
_BUREAUX = (36.0, 76.0, 229.0, 54.0)

# cle, type, libellé, sous-titre, prefixe — de gauche à droite, un quart chacun
_LOCAUX = [
    ("locaux_atelier_technique", "locaux", "Atelier technique", "", ""),
    ("salle_encre", "salle", "Salle d'encre", "", "ENC"),
    ("locaux_archive_info", "locaux", "Archive · salle info", "", ""),
    ("locaux_salle_melanges", "locaux", "Salle des mélanges", "", ""),
]

# salle, code, rangée, ordre de la rangée, position dans la rangée, niveaux
# Rangées A (droite), B (centre), C (gauche) — étagère 1 devant, 3 au fond
# (Eugène, 14/12/2026). Sur une base déjà migrée avec les anciens codes
# G / C / D, la migration salle_encre_rangees_abc les renomme.
_ETAGERES = [
    ("ENC", "C1", "C", 1, 1, 4),
    ("ENC", "C2", "C", 1, 2, 4),
    ("ENC", "B1", "B", 2, 1, 4),
    ("ENC", "B2", "B", 2, 2, 4),
    ("ENC", "B3", "B", 2, 3, 4),
    ("ENC", "A1", "A", 3, 1, 4),
    ("ENC", "A2", "A", 3, 2, 4),
    ("ENC", "A3", "A", 3, 3, 4),
]


def _colonnes(conn, table):
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _plan(conn) -> int:
    if not conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='plan_site_elements'"
    ).fetchone():
        return 0
    bureaux = conn.execute(
        "SELECT id, x, y, w, h, updated_by FROM plan_site_elements WHERE cle='locaux_bureaux'"
    ).fetchone()
    if not bureaux:
        return 0
    x, y, w, h = (float(bureaux[k]) for k in (1, 2, 3, 4))
    if (x, y, w, h) != _BUREAUX or bureaux[5]:
        # Retouché à la main : on ne redessine pas par-dessus.
        return 0
    ordre = conn.execute(
        "SELECT ordre FROM plan_site_elements WHERE id=?", (bureaux[0],)
    ).fetchone()[0] or 0
    quart = w / len(_LOCAUX)
    n = 0
    for i, (cle, typ, lib, st, pre) in enumerate(_LOCAUX):
        cur = conn.execute(
            """INSERT OR IGNORE INTO plan_site_elements
               (cle, type, libelle, sous_titre, x, y, w, h, vertical, prefixe, ordre)
               VALUES (?,?,?,?,?,?,?,?,0,?,?)""",
            (cle, typ, lib, st, round(x + i * quart, 1), y, round(quart, 1), h, pre, ordre + i),
        )
        n += cur.rowcount
    conn.execute("DELETE FROM plan_site_elements WHERE id=?", (bureaux[0],))
    # Les bureaux sont à l'étage : on le dit dans le titre du bâtiment.
    for cle in ("titre_b1", "batiment_1"):
        conn.execute(
            """UPDATE plan_site_elements SET sous_titre='Atelier · bureaux à l''étage'
               WHERE cle=? AND sous_titre='Atelier · bureaux' AND updated_by IS NULL""",
            (cle,),
        )
    return n


def appliquer(conn):
    conn.execute(
        """CREATE TABLE IF NOT EXISTS salle_etageres (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            salle        TEXT    NOT NULL,
            code         TEXT    NOT NULL,
            rangee       TEXT    NOT NULL DEFAULT '',
            rangee_ordre INTEGER NOT NULL DEFAULT 1,
            position     INTEGER NOT NULL DEFAULT 1,
            niveaux      INTEGER NOT NULL DEFAULT 4,
            actif        INTEGER NOT NULL DEFAULT 1,
            updated_at   TEXT,
            updated_by   TEXT,
            UNIQUE (salle, code)
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS encre_inventaires (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            salle         TEXT    NOT NULL,
            date_comptage TEXT    NOT NULL,
            statut        TEXT    NOT NULL DEFAULT 'en_cours',
            commentaire   TEXT,
            ouvert_le     TEXT    NOT NULL,
            ouvert_par    TEXT,
            clos_le       TEXT,
            clos_par      TEXT
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS encre_inventaire_lignes (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            inventaire_id INTEGER NOT NULL REFERENCES encre_inventaires(id) ON DELETE CASCADE,
            matiere_id    INTEGER NOT NULL,
            etagere_id    INTEGER,
            niveau        INTEGER,
            nb_pots       REAL    NOT NULL DEFAULT 0,
            kg_par_pot    REAL    NOT NULL DEFAULT 0,
            commentaire   TEXT,
            saisi_le      TEXT    NOT NULL,
            saisi_par     TEXT
        )"""
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_encre_inv_lignes_inv ON encre_inventaire_lignes(inventaire_id)"
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS encre_inventaire_cloture (
            inventaire_id INTEGER NOT NULL,
            matiere_id    INTEGER NOT NULL,
            stock_rvgi_kg REAL    NOT NULL DEFAULT 0,
            compte_kg     REAL    NOT NULL DEFAULT 0,
            PRIMARY KEY (inventaire_id, matiere_id)
        )"""
    )
    if "contenance_kg" not in _colonnes(conn, "matieres_premieres"):
        conn.execute("ALTER TABLE matieres_premieres ADD COLUMN contenance_kg REAL")

    n_et = 0
    for salle, code, rangee, r_ordre, pos, niv in _ETAGERES:
        cur = conn.execute(
            """INSERT OR IGNORE INTO salle_etageres
               (salle, code, rangee, rangee_ordre, position, niveaux)
               VALUES (?,?,?,?,?,?)""",
            (salle, code, rangee, r_ordre, pos, niv),
        )
        n_et += cur.rowcount
    n_plan = _plan(conn)
    conn.commit()
    print(f"[MySifa] migration {NOM} : {n_plan} local(aux) au plan, {n_et} étagère(s).")
