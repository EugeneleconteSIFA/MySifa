"""
Arrêts détectés sur la vitesse de l'automate : deux réglages par source.

- `arret_vitesse_max` : en dessous de cette vitesse, la machine est à l'arrêt
  (même unité que la variable de rôle « vitesse », m/min sur la Cohésio 2).
  1 par défaut : la vitesse lue vaut 0 à l'arrêt, et quelques dixièmes
  pendant le dernier tour de rouleau ne doivent pas compter comme marche.
- `arret_duree_min_s` : un arrêt plus court est un micro-arrêt, compté en
  bloc (nombre et temps cumulé) sans ligne à lui. 30 s, choix d'Eugène le
  17/12/2026.

Les arrêts eux-mêmes ne vivent pas dans `production.db` : ils sont rangés dans
la base des données machine (`config.MACHINE_SIGNAUX_DB`, table `evenements`).
Étude : `docs/donnees-machine-opcua.md`.
"""

NOM = "machine_sources_arrets"
DEPEND = ["machine_signaux_referentiel"]


def appliquer(conn):
    cols = {r[1] for r in conn.execute("PRAGMA table_info(machine_sources)")}
    if "arret_vitesse_max" not in cols:
        conn.execute("ALTER TABLE machine_sources ADD COLUMN arret_vitesse_max REAL NOT NULL DEFAULT 1")
    if "arret_duree_min_s" not in cols:
        conn.execute("ALTER TABLE machine_sources ADD COLUMN arret_duree_min_s INTEGER NOT NULL DEFAULT 30")
    conn.commit()
