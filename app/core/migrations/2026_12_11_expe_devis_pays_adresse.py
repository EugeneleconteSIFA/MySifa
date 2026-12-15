"""
Demandes de devis transport : pays de destination et adresse de livraison.

Le code postal seul ne suffisait plus : une demande vers la Belgique ou
l'Espagne partait sans que le transporteur sache dans quel pays chiffrer, et
l'adresse exacte (zone industrielle, quai, accès poids lourd) était glissée
dans les contraintes. Deux colonnes, renseignées dès l'écran de création.

Les demandes existantes reçoivent le pays par défaut (config) : elles ont
toutes été faites vers ce pays, et laisser le champ vide ferait passer la
première modification pour un changement de destination.
"""

NOM = "expe_devis_pays_adresse"


def appliquer(conn):
    from config import EXPE_DEVIS_PAYS_DEFAUT

    cols = {r[1] for r in conn.execute("PRAGMA table_info(expe_demandes_devis)").fetchall()}
    if "pays_destination" not in cols:
        conn.execute("ALTER TABLE expe_demandes_devis ADD COLUMN pays_destination TEXT")
    if "adresse_livraison" not in cols:
        conn.execute("ALTER TABLE expe_demandes_devis ADD COLUMN adresse_livraison TEXT")
    conn.execute(
        "UPDATE expe_demandes_devis SET pays_destination=? "
        "WHERE pays_destination IS NULL OR TRIM(pays_destination)=''",
        (EXPE_DEVIS_PAYS_DEFAUT,),
    )
    conn.commit()
