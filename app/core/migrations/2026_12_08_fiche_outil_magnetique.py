"""
Cylindre magnétique de chaque outil, sur la fiche technique.

Access le porte sur sa fiche (`outilmagnetique`, `outilmagnetique2`,
`outilmagnetique3`) et l'imprime dans la case « Mag » de l'OF. Le pont ne le
recopiait pas : un OF créé dans MySifa sortait avec la case vide (constat du
07/12/2026, OF « Marché 788 » : Mag 201-P sur l'OF Access, rien sur celui de
MySifa).
"""

NOM = "fiche_outil_magnetique"

COLONNES = ("outil1_magnetique", "outil2_magnetique", "outil3_magnetique")


def appliquer(conn):
    cols = {r[1] for r in conn.execute("PRAGMA table_info(fiches_techniques)").fetchall()}
    for col in COLONNES:
        if col not in cols:
            conn.execute("ALTER TABLE fiches_techniques ADD COLUMN %s TEXT" % col)
    conn.commit()
