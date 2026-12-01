"""
Réception matière : la date de réception se corrige, la date de saisie reste.

`stock_receptions.created_at` est lue partout comme LA date de réception
(traçabilité, registre FSC, EUDR, fiches bobine). Une livraison saisie après
coup (BL Torraspapel du 24/04/2026 entré le 01/12/2026) doit donc pouvoir
porter sa vraie date dans cette colonne.

Pour ne pas perdre l'horodatage réel de la saisie, la première correction le
recopie dans `saisie_le`, avec l'auteur de la correction dans
`date_corrigee_par`. NULL = date jamais corrigée : `created_at` est alors aussi
la date de saisie.
"""

NOM = "reception_date_corrigee"
DEPEND = ["fsc_reception_verrou_portee_certificat"]


def appliquer(conn):
    cols = {r[1] for r in conn.execute("PRAGMA table_info(stock_receptions)").fetchall()}
    for col in ("saisie_le", "date_corrigee_par"):
        if col not in cols:
            conn.execute(f"ALTER TABLE stock_receptions ADD COLUMN {col} TEXT")
    conn.commit()
