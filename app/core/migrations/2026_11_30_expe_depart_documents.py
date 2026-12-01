"""
MyExpé › Départs — documents joints à un départ (BL, facture transporteur, autre).

Un départ, programmé ou validé, archive ses pièces : le BL signé, la facture
du transporteur, une lettre de voiture ou une preuve de livraison. Plusieurs
fichiers par type sont admis. Un départ invalidé garde ses pièces.

Le fichier vit sur disque sous UPLOADS_ROOT/departs ; la table ne garde que
son nom de stockage, son nom d'origine et qui l'a déposé. Un retrait est
tracé (`supprime_le`, `supprime_par`), rien ne s'efface de la table.
Même forme que `stock_reception_documents`.
"""

NOM = "expe_depart_documents"


def appliquer(conn):
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS expe_depart_documents (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            depart_id      INTEGER NOT NULL,
            type_doc       TEXT    NOT NULL,
            nom_stockage   TEXT    NOT NULL,
            nom_origine    TEXT,
            taille         INTEGER,
            depose_le      TEXT    NOT NULL,
            depose_par     TEXT,
            supprime_le    TEXT,
            supprime_par   TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_edd_depart
            ON expe_depart_documents(depart_id);
        """
    )
    conn.commit()
