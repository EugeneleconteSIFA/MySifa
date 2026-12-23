"""
Planning : une référence générique resservie ne reprend pas l'ancien début.

Le 23/12/2026, le créneau « RECONDITIONNEMENT » (Tempolog, DSI) disparaissait du
planning : des saisies du 27/05 sous la même référence, sur un autre dossier, le
faisaient démarrer en mai et porter 954 h.

Lancer : python3 tests/test_planning_reference_reutilisee.py
"""

import ast
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

SOURCE = (Path(__file__).resolve().parents[1] / "app/routers/planning.py").read_text(encoding="utf-8")


def charger():
    """La fonction seule, sans l'application autour."""
    noms = {"_norm_prod_dossier", "_prod_run_start_for_machine"}
    corps = [n for n in ast.parse(SOURCE).body if isinstance(n, ast.FunctionDef) and n.name in noms]
    lire = lambda s: datetime.fromisoformat(s) if s else None
    env = {"Any": Any, "Optional": Optional, "datetime": datetime,
           "_parse_prod_dt": lire, "_parse_planned_dt": lire}
    exec(compile(ast.Module(body=corps, type_ignores=[]), "planning", "exec"), env)
    return env["_prod_run_start_for_machine"]


def main() -> int:
    demarrage = charger()
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE planning_entries (id INTEGER PRIMARY KEY, group_id TEXT);
        CREATE TABLE production_data (id INTEGER PRIMARY KEY, no_dossier TEXT,
            date_operation TEXT, machine TEXT, planning_entry_id INTEGER);
        INSERT INTO planning_entries VALUES (298,'298'),(881,'881'),(882,'881');
        INSERT INTO production_data VALUES
            (1,'RECONDITIONNEMENT','2026-05-27T17:40:59','DSI',298);
    """)
    m = {"nom": "DSI", "code": "DSI"}
    echecs = []

    def verifier(cas, obtenu, attendu):
        print(("  ok     " if obtenu == attendu else "  ECHEC  ") + cas)
        if obtenu != attendu:
            echecs.append(cas)

    def debut(eid):
        return demarrage(conn, 4, m, "RECONDITIONNEMENT", eid)

    verifier("saisies d'un autre dossier ignorées", debut(881), None)
    verifier("le dossier d'origine garde son début", debut(298), datetime(2026, 5, 27, 17, 40, 59))
    conn.execute("INSERT INTO production_data VALUES (2,'RECONDITIONNEMENT','2026-12-23T07:05:00','DSI',881)")
    verifier("début à la première saisie du dossier", debut(881), datetime(2026, 12, 23, 7, 5))
    verifier("dossier scindé : un seul run", debut(882), datetime(2026, 12, 23, 7, 5))
    conn.execute("INSERT INTO production_data VALUES (3,'RECONDITIONNEMENT','2026-12-23T08:00:00','DSI',NULL)")
    verifier("saisie non rattachée comptée", debut(881), datetime(2026, 12, 23, 7, 5))
    return 1 if echecs else 0


if __name__ == "__main__":
    sys.exit(main())
