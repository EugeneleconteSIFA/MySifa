"""
MyExpé — revalorisation d'une grille tarifaire et activation à date d'effet.

Un transporteur annonce une hausse générale (« +6 % au 1er janvier ») au lieu
d'envoyer une grille neuve. Le geste « Revaloriser » copie les grilles actives
en grilles nouvelles, prix multipliés, et les programme à leur date d'effet :
elles s'activent seules ce jour-là. La grille d'origine reste intacte et
revient si l'on archive la copie.

Colonnes sur `expe_tarif_grilles` :
  revalo_pct              hausse appliquée, en % (NULL = grille importée)
  revalo_source_id        grille copiée
  revalo_frais            1 si la hausse s'applique aussi aux frais annexes
                          fixes du transporteur, à l'activation
  revalo_frais_avant      JSON {id_frais: [valeur, mini]} des frais avant
                          hausse, posé à l'activation ; sert au retour arrière

Nouveau statut : 'programmee' (lignes à actif=0, comme un brouillon, jusqu'à
la date d'effet).
"""

NOM = "expe_tarif_revalorisation"
DEPEND = ["expe_tarif_grilles"]


def appliquer(conn):
    cols = {r[1] for r in conn.execute('PRAGMA table_info("expe_tarif_grilles")').fetchall()}
    for col, typ in (
        ("revalo_pct", "REAL"),
        ("revalo_source_id", "INTEGER"),
        ("revalo_frais", "INTEGER DEFAULT 0"),
        ("revalo_frais_avant", "TEXT"),
    ):
        if col not in cols:
            conn.execute(f"ALTER TABLE expe_tarif_grilles ADD COLUMN {col} {typ}")
    conn.execute(
        """CREATE INDEX IF NOT EXISTS idx_expe_tarif_grilles_programmees
               ON expe_tarif_grilles(statut, date_effet)"""
    )
    conn.commit()
