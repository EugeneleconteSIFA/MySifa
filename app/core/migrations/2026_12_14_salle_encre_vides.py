"""Salle d'encre : emplacements vérifiés vides (Eugène, 14/12/2026).

L'inventaire se fait depuis le QR code de la salle, sur une liste
d'emplacements à cocher. Un emplacement se coche quand son inventaire est
fait : des pots y ont été comptés, ou on a vérifié qu'il n'y avait rien.
Ce second cas n'a pas de ligne d'inventaire : cette table le retient.

Retirée le jour même, puis remise (« je veux pouvoir indiquer aucun pot ») :
même NOM et même table, déjà appliquée sur v1.
"""

NOM = "salle_encre_vides"
DEPEND = ["salle_encre"]


def appliquer(conn):
    conn.execute(
        """CREATE TABLE IF NOT EXISTS encre_inventaire_vides (
            inventaire_id INTEGER NOT NULL REFERENCES encre_inventaires(id) ON DELETE CASCADE,
            etagere_id    INTEGER NOT NULL,
            niveau        INTEGER NOT NULL,
            vu_le         TEXT    NOT NULL,
            vu_par        TEXT,
            PRIMARY KEY (inventaire_id, etagere_id, niveau)
        )"""
    )
    conn.commit()
