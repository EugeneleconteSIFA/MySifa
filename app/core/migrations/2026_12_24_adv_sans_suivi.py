"""
ADV : les comptes de l'administration des ventes qui ne suivent pas de
commandes.

Le rôle ne suffit pas à dire qui suit des commandes : quatre comptes le
portent, trois personnes suivent (décision du 24/12/2026). La liste se règle
dans l'appli, fenêtre « Qui suit quoi ». Un nouveau compte ADV y figure donc de
lui-même ; on l'écarte s'il ne suit rien.

Valeur de départ, une seule fois : à la création de la table. Rejouer la
migration ne ré-écarte pas quelqu'un qu'on a remis dans la liste.
"""

NOM = "adv_sans_suivi"
DEPEND = ["adv_suiveurs"]

DEPART = ("Bruno Stas",)


def appliquer(conn):
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='adv_sans_suivi'").fetchone():
        return
    conn.execute("""
        CREATE TABLE adv_sans_suivi (
            user_id   INTEGER PRIMARY KEY,
            maj_le    TEXT    NOT NULL,
            maj_par   TEXT
        )
    """)
    for nom in DEPART:
        conn.execute("""
            INSERT OR IGNORE INTO adv_sans_suivi (user_id, maj_le, maj_par)
            SELECT id, '2026-12-24T00:00:00', 'migration' FROM users
             WHERE nom = ? AND role = 'administration_ventes'
        """, (nom,))
    conn.commit()
