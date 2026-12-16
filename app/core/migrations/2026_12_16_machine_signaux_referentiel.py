"""
Référentiel des données machine lues sur les automates (OPC UA).

Le 16/12/2026 on découvre que l'enrouleur de la Cohésio 2 publie ~300
variables en OPC UA (vitesse, compteurs, diamètre, alarmes). Un collecteur posé
sur un poste du réseau SIFA les lit et les pousse à MySifa
(`/api/bridge/machine/signaux`). Étude : `docs/donnees-machine-opcua.md`.

Ce fichier ne crée QUE le référentiel, petit et précieux, qui vit dans
`production.db` et suit ses sauvegardes :

- `machine_sources` : quelle machine, quel serveur, à quel rythme ;
- `machine_variables` : ce que chaque variable veut dire (libellé, unité,
  rôle), sa bande morte et s'il faut l'enregistrer.

Les VALEURS, elles, n'entrent jamais dans `production.db` : elles vont dans
deux bases séparées (`config.MACHINE_SIGNAUX_DB`, `MACHINE_SIGNAUX_BRUTS_DB`),
que la promotion ne copie ni ne restaure. Une restauration de `production.db`
après une promotion ratée n'efface donc aucune donnée machine.

Seed : la source de la Cohésio 2, retrouvée par son code machine. Sur une base
où ce code n'existe pas, rien n'est créé. Les variables ne sont pas seedées :
le collecteur les déclare au premier envoi, et Paramètres les qualifie.
"""

NOM = "machine_signaux_referentiel"


def appliquer(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS machine_sources (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            machine_id    INTEGER NOT NULL REFERENCES machines(id),
            libelle       TEXT    NOT NULL,
            protocole     TEXT    NOT NULL DEFAULT 'opcua',
            adresse       TEXT    NOT NULL,
            espace        TEXT,
            intervalle_ms INTEGER NOT NULL DEFAULT 1000,
            actif         INTEGER NOT NULL DEFAULT 1,
            created_at    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime')),
            UNIQUE (machine_id, adresse, espace)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS machine_variables (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            source_id   INTEGER NOT NULL REFERENCES machine_sources(id),
            nom         TEXT    NOT NULL,
            libelle     TEXT,
            unite       TEXT,
            role        TEXT    NOT NULL DEFAULT 'mesure',
            type_valeur TEXT,
            bande_morte REAL    NOT NULL DEFAULT 0,
            enregistrer INTEGER NOT NULL DEFAULT 1,
            created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime')),
            UNIQUE (source_id, nom)
        )
    """)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_machine_variables_source "
        "ON machine_variables(source_id, role)"
    )

    cur = conn.execute("""
        INSERT OR IGNORE INTO machine_sources
            (machine_id, libelle, protocole, adresse, espace, intervalle_ms, actif)
        SELECT id, 'Enrouleur tourelle', 'opcua',
               'opc.tcp://192.168.100.55:4840',
               'ns=2;s=Application.VEP_VARIABLES', 1000, 1
          FROM machines WHERE code = 'C2'
    """)
    conn.commit()
    print(f"[MySifa] migration {NOM} : {cur.rowcount} source(s) seedée(s).")
