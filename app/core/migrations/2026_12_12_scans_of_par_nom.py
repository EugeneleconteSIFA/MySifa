"""
Scans d'OF sans numéro de commande dans le nom (12/12/2026).

« Marché 726 960-0001 », « Stock 961-0008 », « 1153-0030 01-04-26 » : l'import
ne lisait qu'un numéro 99xxxxx, ces scans restaient sans OF alors que l'OF
existe, numéroté pareil (« Marché 726 », « Stock 961/0008 »). Chacun est
rattaché à l'OF de son produit dont le numéro ressemble le plus au nom, un seul,
sinon rien. Voir `of_scan_lecture.of_par_nom`.
"""

NOM = "scans_of_par_nom"
DEPEND = ["scans_of_autre_produit"]


def appliquer(conn):
    try:
        from app.services.of_scan_lecture import rattacher_par_nom
        b = rattacher_par_nom(conn)
    except Exception as e:
        print(f"[MySifa] migration {NOM} : reprise impossible ({type(e).__name__}).")
        return
    conn.commit()
    print(f"[MySifa] migration {NOM} : {b['rattaches']} scan(s) rattaché(s) sur {b['examines']} sans numéro.")
