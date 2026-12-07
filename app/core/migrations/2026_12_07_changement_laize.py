"""
Changement de laize en cours de dossier (formulaire « changement_laize »).

Le conducteur change de laize sans changer de dossier : il relève le compteur
machine (production_data.metrage_compteur de la saisie) et désigne, pour
chaque matière en bobine qu'il remplace, la laize montée. Une ligne par
matière changée, rattachée à la saisie.

Rien ne sort du stock à ce moment-là : le déstockage de clôture (89) répartit
chaque matière entre ses laizes au prorata des métrages relevés
(app/services/changement_laize.py).

Seed SIFA : le code 96 (« Changement de laize », créé le 07/12/2026) ouvre ce
formulaire. Comme pour la maintenance, c'est l'attribut `formulaire` du code,
pas son numéro, qui décide ; il se règle dans Paramètres › Opérations.
"""

NOM = "prod_changements_laize"
DEPEND = ["operation_codes_formulaire"]

_SEED = {"96": "changement_laize"}


def appliquer(conn):
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS prod_changements_laize (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            saisie_id      INTEGER NOT NULL,
            matiere_id     INTEGER NOT NULL,
            laize_id       INTEGER NOT NULL,
            laize_avant_id INTEGER,
            created_at     TEXT NOT NULL
                           DEFAULT (strftime('%Y-%m-%dT%H:%M:%S','now','localtime')),
            created_by     TEXT,
            UNIQUE (saisie_id, matiere_id)
        );
        CREATE INDEX IF NOT EXISTS idx_prod_chgt_laize_saisie
            ON prod_changements_laize(saisie_id);
        """
    )
    cols = {r[1] for r in conn.execute('PRAGMA table_info("operation_codes")').fetchall()}
    n = 0
    if "formulaire" in cols:
        for code, formulaire in _SEED.items():
            cur = conn.execute(
                "UPDATE operation_codes SET formulaire = ? "
                "WHERE code = ? AND COALESCE(formulaire, '') = ''",
                (formulaire, code),
            )
            n += cur.rowcount or 0
    conn.commit()
    print(f"[MySifa] migration {NOM} : table prête, {n} code(s) relié(s) au formulaire.")
