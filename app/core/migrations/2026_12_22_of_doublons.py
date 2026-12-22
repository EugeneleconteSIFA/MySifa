"""Un même OF écrit deux fois : numéros réunis, paires écartées, lignes retirées.

- `of_numeros_alias` : l'ancien numéro d'un OF réuni. Le pont Access continue
  de l'envoyer ; sans cette mémoire il recréerait le doublon.
- `of_doublons_ecartes` : « ce sont deux OF différents », pour ne plus le
  redemander. of_a < of_b.
- `of_doublons_reunis` : la ligne retirée, en entier.
"""

NOM = "of_doublons"


def appliquer(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS of_numeros_alias (
        cle    TEXT NOT NULL,
        of_id  INTEGER NOT NULL,
        numero TEXT,
        le     TEXT,
        PRIMARY KEY (cle, of_id))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS of_doublons_ecartes (
        of_a INTEGER NOT NULL,
        of_b INTEGER NOT NULL,
        par  TEXT,
        le   TEXT,
        PRIMARY KEY (of_a, of_b))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS of_doublons_reunis (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        garde_id    INTEGER NOT NULL,
        retire_id   INTEGER NOT NULL,
        retire_json TEXT NOT NULL,
        par         TEXT,
        le          TEXT)""")
    conn.commit()
