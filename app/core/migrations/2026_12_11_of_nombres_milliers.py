"""
Nombres à milliers mal lus à l'import des PDF d'OF (11/12/2026).

« Quantité bobines 3 080,00 » était enregistré 3 (OF 9932219 à 9932290 ; une
centaine d'OF). Le PDF de chaque OF suspect est relu ; un champ n'est corrigé
que s'il vaut encore exactement l'ancienne lecture. Voir
`app/services/of_reprise_nombres.py`.
"""

NOM = "of_nombres_milliers_pdf"
# Relit ~140 PDF : ~50 s sur la base de prod. Pas de changement de schéma,
# donc rien qui doive être prêt avant que l'application réponde.
EN_FOND = True


def appliquer(conn):
    try:
        from app.services.of_reprise_nombres import reprendre
        b = reprendre(conn)
    except Exception as e:
        print(f"[MySifa] migration {NOM} : reprise impossible ({type(e).__name__}).")
        return
    conn.commit()
    print(f"[MySifa] migration {NOM} : {len(b['corriges'])} OF corrigé(s), "
          f"{b['lus']} PDF relu(s), {b['sans_pdf']} sans PDF, {b['erreurs']} erreur(s).")
