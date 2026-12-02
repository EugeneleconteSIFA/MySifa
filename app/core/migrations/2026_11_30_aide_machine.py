"""
Aide machine (Saisie Production) : fiches de formation et de dépannage, et
historique des questions posées à l'assistant.

- `aide_machine_fiches` : une fiche par routine, réglage ou procédure, en
  markdown léger. `machines` est une liste JSON de noms de machine ; vide =
  toutes les machines. `cle` identifie une fiche reprise d'un livret ou d'une
  affiche, pour que le seed reste rejouable sans doublon.
- `aide_machine_questions` : chaque question posée à l'assistant, sa réponse
  (JSON), le contexte, et l'avis du conducteur (utile / pas utile).

Les notices et documents constructeur ne sont pas ici : ils vivent dans la GED
(explorateur de documents), sous le dossier « Documentation machines », que le
service crée à la première ouverture de l'onglet.

Seed : les livrets atelier (Cohésio, Errepi) et les affiches machine, convertis
par scripts/aide_machine_fiches_depuis_affiches.py.
"""

import json
import os
from datetime import datetime

NOM = "aide_machine_fiches_questions"


def _seed_path():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "donnees",
                        "aide_machine_fiches_2026_11_30.json")


def appliquer(conn):
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS aide_machine_fiches (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          cle TEXT UNIQUE,
          titre TEXT NOT NULL,
          theme TEXT NOT NULL DEFAULT 'formation',
          machines TEXT NOT NULL DEFAULT '[]',
          equipement TEXT NOT NULL DEFAULT '',
          source TEXT NOT NULL DEFAULT '',
          source_url TEXT NOT NULL DEFAULT '',
          contenu TEXT NOT NULL DEFAULT '',
          ordre INTEGER NOT NULL DEFAULT 0,
          actif INTEGER NOT NULL DEFAULT 1,
          cree_le TEXT NOT NULL,
          maj_le TEXT,
          maj_par TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_aide_machine_fiches_theme ON aide_machine_fiches(theme, actif);

        CREATE TABLE IF NOT EXISTS aide_machine_questions (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER,
          user_nom TEXT,
          machine TEXT NOT NULL DEFAULT '',
          no_dossier TEXT,
          question TEXT NOT NULL,
          reponse TEXT NOT NULL DEFAULT '{}',
          modele TEXT,
          avec_photo INTEGER NOT NULL DEFAULT 0,
          avis INTEGER,
          cree_le TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_aide_machine_questions_machine ON aide_machine_questions(machine, cree_le);
        """
    )
    n = 0
    try:
        with open(_seed_path(), encoding="utf-8") as fh:
            fiches = json.load(fh)
    except Exception as e:
        print(f"[MySifa] migration {NOM} : seed illisible ({e}).")
        fiches = []
    now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    for f in fiches:
        cur = conn.execute(
            """INSERT OR IGNORE INTO aide_machine_fiches
               (cle, titre, theme, machines, equipement, source, source_url, contenu, ordre, actif, cree_le)
               VALUES (?,?,?,?,?,?,?,?,?,1,?)""",
            (f["cle"], f["titre"], f["theme"], json.dumps(f.get("machines") or [], ensure_ascii=False),
             f.get("equipement") or "", f.get("source") or "", f.get("source_url") or "",
             f.get("contenu") or "", int(f.get("ordre") or 0), now),
        )
        n += cur.rowcount or 0
    conn.commit()
    print(f"[MySifa] migration {NOM} : {n} fiche(s) reprise(s) des livrets et affiches atelier.")
