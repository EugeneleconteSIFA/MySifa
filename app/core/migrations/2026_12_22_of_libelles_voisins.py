"""
Libellés de la colonne voisine dans les OF lus en PDF (22/12/2026).

« Bobine de 550 étiquettes Cartons 21 » → « Bobine de 550 étiquettes »
(~390 OF). Rejouable : une valeur propre n'est plus touchée. Voir
`app/services/of_texte_colonnes.py`.
"""

NOM = "of_libelles_voisins_pdf"


def appliquer(conn):
    try:
        from app.services.of_texte_colonnes import reprendre
        n = reprendre(conn)
    except Exception as e:
        print(f"[MySifa] migration {NOM} : reprise impossible ({type(e).__name__}).")
        return
    conn.commit()
    print(f"[MySifa] migration {NOM} : {n} OF nettoyé(s).")
