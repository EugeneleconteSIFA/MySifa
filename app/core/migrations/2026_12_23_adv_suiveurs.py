"""
ADV : qui suit quelle commande.

RVGI porte l'ADV d'une commande dans `cde_entete.operateur`, un numéro. Deux
tables, dans la base MySifa :

- `adv_operateurs` : à quel compte MySifa correspond un opérateur RVGI (réglé
  une fois dans l'appli, fenêtre « Qui suit quoi ») ;
- `adv_suiveurs` : une commande confiée à quelqu'un d'autre que son opérateur
  (congés, reprise d'un client). Absente = l'opérateur RVGI.
"""

NOM = "adv_suiveurs"
DEPEND = ["adv_suivi_commandes"]


def appliquer(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS adv_operateurs (
            operateur INTEGER PRIMARY KEY,
            user_id   INTEGER NOT NULL,
            maj_le    TEXT    NOT NULL,
            maj_par   TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS adv_suiveurs (
            numero    TEXT    PRIMARY KEY,
            user_id   INTEGER NOT NULL,
            maj_le    TEXT    NOT NULL,
            maj_par   TEXT
        )
    """)
    conn.commit()
