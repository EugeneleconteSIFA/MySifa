"""
Planning RH › Heures : récapitulatif des heures par salarié, pour la paie.

Source des heures : la pointeuse de l'entreprise, importée par fichier. Elle est
indépendante des arrivées et départs de la saisie de production (codes 86/87).

- `rh_pointages` : pointages bruts, jamais modifiés. Clé (badge, horodatage) :
  réimporter un fichier n'ajoute rien.
- `rh_pointages_imports` : qui a importé quoi, quand.
- `rh_pointeuse_badges` : numéro de badge → compte MySifa.
- `rh_horaires_salarie` : horaire propre à un salarié, avec sa date d'effet
  (journée, journée continue, exception). Prioritaire sur l'horaire machine.
- `rh_heures_corrections` : correction d'un jour (pointage, horaire du jour) ou
  vérification. Une correction n'est jamais écrasée : elle est annulée et la
  suivante s'ajoute, l'historique reste lisible.
- `rh_recup_mouvements` : heures dues et heures rattrapées.
- `rh_heures_reglages` : seuils, taux, tolérance, plage de nuit. Le taux de nuit
  part vide : l'écran le signale comme manquant.

`rh_machine_config` reçoit l'horaire du vendredi, celui du samedi et la pause.
Le vendredi vivait en dur dans la page (6h40–13h, 13h–19h20) : sans lui, chaque
semaine du matin produirait 1h15 d'heures sup inexistantes.

`rh_motifs_absence` reçoit `compte_seuil` : l'absence compte-t-elle dans le
seuil des heures sup ? CP et formation oui, le reste non (réglable).
"""

NOM = "rh_heures_paie"
DEPEND = ["rh_demandes_motifs", "rh_conges_jours_cp"]

_REGLAGES = {
    "tolerance_min": "20",
    "doublon_min": "15",
    "seuil1_h": "35",
    "seuil2_h": "43",
    "taux1_pct": "25",
    "taux2_pct": "50",
    "nuit_debut": "21:00",
    "nuit_fin": "05:00",
    "taux_nuit_pct": "",
    "jour_reference_h": "7",
    "feries_dans_seuil": "0",
    "journee_debut": "08:00",
    "journee_fin": "16:00",
    "journee_pause_min": "60",
    "continue_pause_min": "20",
}

# (code, libellé, ordre) — rubriques de la fiche individuelle sans motif existant.
_MOTIFS = (
    ("absence_injustifiee", "Absence injustifiée", 7),
    ("enfant_malade", "Congé enfant malade", 7),
    ("paternite", "Congé paternité", 8),
)

_COLONNES_MACHINE = (
    ("matin_debut_ven", "TEXT"), ("matin_fin_ven", "TEXT"),
    ("aprem_debut_ven", "TEXT"), ("aprem_fin_ven", "TEXT"),
    ("samedi_debut", "TEXT"), ("samedi_fin", "TEXT"),
    ("pause_min", "INTEGER NOT NULL DEFAULT 20"),
)


def _colonnes(conn, table):
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def appliquer(conn):
    conn.execute(
        """CREATE TABLE IF NOT EXISTS rh_pointages_imports (
               id           INTEGER PRIMARY KEY AUTOINCREMENT,
               fichier      TEXT NOT NULL,
               nb_lus       INTEGER NOT NULL DEFAULT 0,
               nb_nouveaux  INTEGER NOT NULL DEFAULT 0,
               du           TEXT,
               au           TEXT,
               importe_le   TEXT NOT NULL,
               importe_par  TEXT
           )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS rh_pointages (
               id          INTEGER PRIMARY KEY AUTOINCREMENT,
               badge       TEXT NOT NULL,
               horodatage  TEXT NOT NULL,
               import_id   INTEGER REFERENCES rh_pointages_imports(id),
               UNIQUE(badge, horodatage)
           )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS rh_pointeuse_badges (
               badge          TEXT PRIMARY KEY,
               nom_pointeuse  TEXT,
               user_id        INTEGER REFERENCES users(id),
               modifie_le     TEXT,
               modifie_par    TEXT
           )"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS ix_rh_badges_user ON rh_pointeuse_badges(user_id)")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS rh_horaires_salarie (
               id          INTEGER PRIMARY KEY AUTOINCREMENT,
               user_id     INTEGER NOT NULL REFERENCES users(id),
               libelle     TEXT NOT NULL,
               debut       TEXT NOT NULL,
               fin         TEXT NOT NULL,
               debut_ven   TEXT,
               fin_ven     TEXT,
               pause_min   INTEGER NOT NULL DEFAULT 20,
               date_effet  TEXT NOT NULL,
               date_fin    TEXT,
               cree_le     TEXT NOT NULL,
               cree_par    TEXT
           )"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS ix_rh_horaires_user ON rh_horaires_salarie(user_id, date_effet)")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS rh_heures_corrections (
               id           INTEGER PRIMARY KEY AUTOINCREMENT,
               user_id      INTEGER NOT NULL REFERENCES users(id),
               jour         TEXT NOT NULL,
               nature       TEXT NOT NULL,
               ancienne     TEXT,
               nouvelle     TEXT NOT NULL,
               motif        TEXT NOT NULL,
               cree_le      TEXT NOT NULL,
               cree_par     TEXT,
               annulee_le   TEXT,
               annulee_par  TEXT
           )"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS ix_rh_corrections_jour ON rh_heures_corrections(user_id, jour)")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS rh_recup_mouvements (
               id           INTEGER PRIMARY KEY AUTOINCREMENT,
               user_id      INTEGER NOT NULL REFERENCES users(id),
               jour         TEXT NOT NULL,
               sens         TEXT NOT NULL,
               minutes      INTEGER NOT NULL,
               motif        TEXT,
               cree_le      TEXT NOT NULL,
               cree_par     TEXT,
               annule_le    TEXT,
               annule_par   TEXT
           )"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS ix_rh_recup_user ON rh_recup_mouvements(user_id, jour)")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS rh_heures_reglages (
               cle          TEXT PRIMARY KEY,
               valeur       TEXT,
               modifie_le   TEXT,
               modifie_par  TEXT
           )"""
    )
    for cle, valeur in _REGLAGES.items():
        conn.execute("INSERT OR IGNORE INTO rh_heures_reglages (cle, valeur) VALUES (?, ?)", (cle, valeur))

    # Horaires machine : vendredi, samedi, pause. Les valeurs SIFA ne sont posées
    # qu'au premier passage, et seulement sur les lignes qui portent encore le
    # réglage d'origine : un horaire saisi depuis n'est pas écrasé.
    n = 0
    cols = _colonnes(conn, "rh_machine_config")
    premier = "matin_debut_ven" not in cols
    for nom, typ in _COLONNES_MACHINE:
        if nom not in cols:
            conn.execute(f"ALTER TABLE rh_machine_config ADD COLUMN {nom} {typ}")
    if premier:
        # Cohésio 2 : réglée sur 5h–21h, pointée 5h25–20h30 (relevé du 23/12/2026).
        conn.execute(
            """UPDATE rh_machine_config
                  SET matin_debut='05:25', aprem_fin='20:30', updated_at=datetime('now')
                WHERE matin_debut='05:00' AND matin_fin='13:00'
                  AND aprem_debut='13:00' AND aprem_fin='21:00' AND mode_alternance='alterne'""")
        conn.execute(
            """UPDATE rh_machine_config SET aprem_fin='20:30', updated_at=datetime('now')
                WHERE matin_debut='05:25' AND aprem_fin='20:35'""")
        n = conn.execute(
            """UPDATE rh_machine_config
                  SET matin_debut_ven='06:40', matin_fin_ven='13:00',
                      aprem_debut_ven='13:00', aprem_fin_ven='19:20'
                WHERE matin_debut='05:25' AND matin_fin='13:00'""").rowcount

    if "compte_seuil" not in _colonnes(conn, "rh_motifs_absence"):
        conn.execute("ALTER TABLE rh_motifs_absence ADD COLUMN compte_seuil INTEGER NOT NULL DEFAULT 0")
        conn.execute("UPDATE rh_motifs_absence SET compte_seuil=1 WHERE decompte='cp' OR code='formation'")
    for code, libelle, ordre in _MOTIFS:
        conn.execute(
            """INSERT OR IGNORE INTO rh_motifs_absence (code, libelle, decompte, demandable, ordre)
               VALUES (?, ?, 'aucun', 0, ?)""", (code, libelle, ordre))
    conn.commit()
    print(f"[MySifa] migration {NOM} : tables des heures créées, "
          f"{n} machine(s) avec horaire du vendredi.")
