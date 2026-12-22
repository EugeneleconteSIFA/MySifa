"""
« Date création 0 » sur 607 fiches : Access garde 0 dans la case jamais
remplie, et la première copie intégrale l'a reprise. La case redevient vide ;
le pont ne renvoie plus ce 0 (access_brut.traduire).
"""

NOM = "fiches_date_creation_zero"
DEPEND = ["access_copie_integrale"]


def appliquer(conn):
    conn.execute("UPDATE fiches_techniques SET date_creation = NULL WHERE date_creation = '0'")
