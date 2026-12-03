"""
MyQualité, non-conformités : liste des personnes prévenues d'une étape majeure.

`nc_destinataires_internes` : une ligne par utilisateur prévenu par email quand
une étape majeure est ajoutée. Table vide = liste jamais réglée : on prévient
alors les rôles de NC_ETAPE_MAJEURE_ROLES (config.py), comme avant. La liste
se règle depuis la fiche d'une NC (« Enregistrer comme liste par défaut ») ;
à chaque envoi, on peut aussi retirer ou ajouter quelqu'un pour cette fois.
"""

NOM = "qualite_nc_destinataires_internes"


def appliquer(conn):
    conn.execute(
        """CREATE TABLE IF NOT EXISTS nc_destinataires_internes (
               user_id    INTEGER PRIMARY KEY,
               ajoute_par INTEGER,
               ajoute_le  TEXT NOT NULL
           )"""
    )
    conn.commit()
