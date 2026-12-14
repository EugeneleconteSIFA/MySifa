"""Salle d'encre : rangées renommées A / B / C (Eugène, 14/12/2026).

La première version de `salle_encre` nommait les rangées Gauche / Centre /
Droite et les étagères G1…, C1…, D1…. Elles deviennent A (ancienne droite),
B (centre) et C (gauche). Les identifiants ne changent pas : les lignes
d'inventaire déjà saisies restent sur leur étagère.

Ne renomme qu'une étagère encore conforme à l'ancien seed (même code, même
rangée) : une étagère retouchée depuis l'écran n'est pas touchée. Passage par
des codes provisoires, parce que l'ancien C1 (centre) doit libérer son code
pour l'ancien G1 (gauche).
"""

NOM = "salle_encre_rangees_abc"
DEPEND = ["salle_encre"]

# ancien code, ancienne rangée -> nouveau code, nouvelle rangée
_RENOMMAGE = [
    ("G1", "Gauche", "C1", "C"), ("G2", "Gauche", "C2", "C"),
    ("C1", "Centre", "B1", "B"), ("C2", "Centre", "B2", "B"), ("C3", "Centre", "B3", "B"),
    ("D1", "Droite", "A1", "A"), ("D2", "Droite", "A2", "A"), ("D3", "Droite", "A3", "A"),
]


def appliquer(conn):
    ids = {}
    for ancien, rangee, nouveau, _ in _RENOMMAGE:
        r = conn.execute(
            "SELECT id FROM salle_etageres WHERE salle='ENC' AND code=? AND rangee=?",
            (ancien, rangee),
        ).fetchone()
        if r:
            ids[ancien] = r[0]
    for ancien, i in ids.items():
        conn.execute("UPDATE salle_etageres SET code=? WHERE id=?", ("TMP" + ancien, i))
    n = 0
    for ancien, _, nouveau, rangee in _RENOMMAGE:
        if ancien not in ids:
            continue
        if conn.execute(
            "SELECT 1 FROM salle_etageres WHERE salle='ENC' AND code=? AND id<>?",
            (nouveau, ids[ancien]),
        ).fetchone():
            # Code déjà pris par une étagère créée à la main : on remet l'ancien.
            conn.execute("UPDATE salle_etageres SET code=? WHERE id=?", (ancien, ids[ancien]))
            continue
        conn.execute(
            "UPDATE salle_etageres SET code=?, rangee=? WHERE id=?", (nouveau, rangee, ids[ancien])
        )
        n += 1
    conn.commit()
    print(f"[MySifa] migration {NOM} : {n} étagère(s) renommée(s).")
