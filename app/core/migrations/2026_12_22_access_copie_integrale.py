"""
Copie intégrale d'Access, et colonnes des données que le pont ne lisait pas.

Le pont ne transmettait qu'une liste de colonnes choisies : tout le reste
(tolérance, bobinettes complètes, remplacements, outillage…) manquait sur les
fiches et les OF de MySifa. `access_brut` garde chaque ligne d'Access telle
quelle ; les colonnes ajoutées ici portent ce que la feuille affiche.
"""

NOM = "access_copie_integrale"

FICHES = (
    "date_creation", "eti_coins", "mod_nb_avance", "outil1_numero_fournisseur",
    "support_remplacement", "glassine_remplacement", "matiere_longueur",
    "matiere_protect", "matiere_divers", "qte_type", "qte_unite",
    "tete4_pantone", "tete4_couleur", "tete4_anilox", "tete4_composition",
    "impression_divers", "enroulement_commentaires", "tolerance",
    "bobinettes_completes", "nb_etiq_numerique", "problemes",
    "plieuse_nb_dents", "plieuse_nb_pouces", "plieuse_timing_cam", "plieuse_pos_cam",
)
OF = tuple("outil_%d_%s" % (n, c) for n in (1, 2)
           for c in ("nb_tours", "vitesse", "press_dec"))


def _ajouter(conn, table, colonnes):
    presentes = {r[1] for r in conn.execute("PRAGMA table_info(%s)" % table).fetchall()}
    for col in colonnes:
        if presentes and col not in presentes:
            conn.execute("ALTER TABLE %s ADD COLUMN %s TEXT" % (table, col))


def appliquer(conn):
    conn.execute(
        """CREATE TABLE IF NOT EXISTS access_brut (
               source    TEXT NOT NULL,
               cle       TEXT NOT NULL,
               donnees   TEXT NOT NULL,
               passage   TEXT,
               recu_le   TEXT NOT NULL,
               PRIMARY KEY (source, cle)
           )"""
    )
    _ajouter(conn, "fiches_techniques", FICHES)
    _ajouter(conn, "of_imports", OF)
    conn.commit()
