# -*- coding: utf-8 -*-
"""Promotion : état de la CI de staging et retour à la version précédente.

Le 30/11/2026, la CI prenait 6 à 7 min (tests en série) quand promote_v2.sh
n'attendait que 5 min : le bouton se cliquait à l'aveugle et la promotion
tombait. Le statut lit désormais les checks GitHub du commit à promouvoir, et
une promotion ratée ou regrettée se défait par « Revenir à la version
précédente » (promote_v2.sh --restaurer).
"""
import io
import json
import os
import sqlite3
import sys
import tempfile
from unittest import mock

sys.path.insert(0, ".")
import database  # noqa: F401,E402  (shim d'abord, cf. CLAUDE.md)

from app.routers import settings as st  # noqa: E402

ko = 0


def check(libelle, ok, detail=""):
    global ko
    if not ok:
        ko += 1
    print(f"  {'OK ' if ok else 'KO '} {libelle}" + (f" — {detail}" if detail and not ok else ""))


class _Rep(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _avec_runs(runs):
    corps = json.dumps({"check_runs": runs}).encode()
    return mock.patch("urllib.request.urlopen", return_value=_Rep(corps))


def run(status, conclusion=None):
    return {"status": status, "conclusion": conclusion,
            "started_at": "2026-11-30T10:31:44Z", "html_url": "https://github.com/x/run"}


print("État de la CI")
cas = [
    ("vert", [run("completed", "success")]),
    ("en_cours", [run("in_progress")]),
    ("en_cours", []),  # aucun check encore créé : le run n'a pas démarré
    ("rouge", [run("completed", "failure")]),
    ("rouge", [run("completed", "cancelled")]),
    ("en_cours", [run("completed", "failure"), run("queued")]),
]
for i, (attendu, runs) in enumerate(cas):
    st._CI_CACHE.clear()
    with _avec_runs(runs):
        etat = st._etat_ci(f"sha{i}")["etat"]
    check(f"{attendu:<8} ← {[r['status'] + '/' + str(r['conclusion']) for r in runs]}", etat == attendu, etat)

st._CI_CACHE.clear()
with mock.patch("urllib.request.urlopen", side_effect=OSError("réseau")):
    check("GitHub injoignable → inconnu, sans lever", st._etat_ci("abc")["etat"] == "inconnu")

st._CI_CACHE.clear()
with _avec_runs([run("completed", "success")]) as m:
    st._etat_ci("cache")
    st._etat_ci("cache")
    check("cache : un seul appel GitHub par commit", m.call_count == 1, str(m.call_count))

print("Cible de restauration")
with tempfile.TemporaryDirectory() as d:
    db = os.path.join(d, "v2.db")
    con = sqlite3.connect(db)
    con.execute("""CREATE TABLE promotion_history (id INTEGER PRIMARY KEY AUTOINCREMENT,
        started_at TEXT, statut TEXT, version_avant TEXT, head_avant TEXT, head_apres TEXT)""")
    con.executemany(
        "INSERT INTO promotion_history (started_at, statut, version_avant, head_avant, head_apres) VALUES (?,?,?,?,?)",
        [("2026-11-28T10:00:00", "success", "3.6.0", "a" * 40, "b" * 40),
         ("2026-11-30T11:00:00", "success", "3.6.1", "b" * 40, "c" * 40),
         ("2026-11-30T12:00:00", "failed", "3.6.2", "c" * 40, "d" * 40)],
    )
    con.commit()
    con.close()
    with mock.patch.object(st, "V2_DB_PATH", db):
        c = st._cible_restauration("c" * 40)
        check("HEAD posé par une promotion → son HEAD d'avant", c and c["head"] == "b" * 7 and c["version"] == "3.6.1", str(c))
        c = st._cible_restauration("b" * 40)
        check("après restauration, un second clic remonte d'un cran", c and c["head"] == "a" * 7, str(c))
        check("HEAD inconnu → aucune cible", st._cible_restauration("d" * 40) is None)

print("Script")
src = open("scripts/promote_v2.sh", encoding="utf-8").read()
check("mode --restaurer transmis à l'unité détachée", "--setenv=PROMOTE_MODE=" in src)
check("restauration : la base n'est pas restaurée", 'record_promotion "restaure"' in src and 'cp "$BACKUP_FILE" "$DB_PATH"' not in src.split('if [[ "$MODE" == "restaurer" ]]')[1].split("exit 0")[0])
check("attente CI ≥ 10 min", "CI_ATTENTE_MAX=600" in src)

print()
print("ECHEC" if ko else "Tout est vert.")
sys.exit(1 if ko else 0)
