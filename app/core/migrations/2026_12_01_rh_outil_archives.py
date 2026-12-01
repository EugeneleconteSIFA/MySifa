"""
Archives de MyRH : un employé qui quitte l'entreprise sort de la liste
active sans perdre son dossier (formations, documents, pièces jointes).

Colonnes ajoutées à rh_outil_membres :
- archive_le / archive_par : horodatage et auteur de l'archivage (NULL = actif) ;
- date_sortie (AAAA-MM-JJ) et motif_sortie (config.RH_OUTIL_MOTIFS_SORTIE).
Restaurer remet archive_le à NULL et garde la date et le motif pour
l'historique jusqu'au prochain archivage.
"""

NOM = "rh_outil_archives"
DEPEND = ["rh_outil_membres"]


def appliquer(conn):
    cols = {r[1] for r in conn.execute("PRAGMA table_info(rh_outil_membres)").fetchall()}
    for col in ("archive_le", "archive_par", "date_sortie", "motif_sortie"):
        if col not in cols:
            conn.execute(f"ALTER TABLE rh_outil_membres ADD COLUMN {col} TEXT")
    conn.commit()
