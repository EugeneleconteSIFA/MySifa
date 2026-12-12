"""
Scans d'OF rattachés à l'OF d'un autre produit (12/12/2026).

Une commande à plusieurs lignes a un OF par ligne, souvent au même numéro
(9932170 : cinq OF, cinq produits). L'import prenait le plus récent : les cinq
scans pointaient l'OF de la L5. Chaque scan dont l'OF porte un autre produit est
rattaché au seul OF du numéro qui porte le sien (la ligne du nom de fichier
départage), sinon détaché. Voir `of_scan_lecture.corriger_rattachements`.
"""

NOM = "scans_of_autre_produit"


def appliquer(conn):
    try:
        from app.services.of_scan_lecture import corriger_rattachements
        b = corriger_rattachements(conn)
    except Exception as e:
        print(f"[MySifa] migration {NOM} : reprise impossible ({type(e).__name__}).")
        return
    conn.commit()
    print(f"[MySifa] migration {NOM} : {b['examines']} scan(s) sur un OF d'un autre produit, "
          f"{b['rattaches']} rattaché(s) au bon OF, {b['detaches']} détaché(s).")
