"""
MyCompta — Import Factor : un journal et un compte de centralisation par relevé.

Jusqu'ici `compta_banques` donnait UN compte par code vendeur. Or le factor
fournit deux relevés par code vendeur (compte affacturage « CAF », compte
courant « CCV »), chacun avec son journal et son compte : le CCV France et le
CAF Export sortaient sur le mauvais compte. La clé devient
(code vendeur, codification).

Valeurs communiquées par la comptabilité le 23/12/2026, modifiables dans
MyCompta › Relevés factor. `compta_banques` n'est plus lue ; elle reste en
place pour qu'un retour arrière de version fonctionne.
"""

NOM = "compta_releves_factor"

RELEVES = [
    # code vendeur, codification, journal, compte, libellé
    ("98", "CAF", "VLF", "519320000000", "France — compte affacturage"),
    ("98", "CCV", "BVF", "512320000000", "France — compte courant"),
    ("100", "CAF", "VLF", "519330000000", "Export — compte affacturage"),
    ("100", "CCV", "BVC", "512330000000", "Export — compte courant"),
]


def appliquer(conn):
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS compta_releves_factor (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            code_vendeur  TEXT NOT NULL,
            codification  TEXT NOT NULL,
            journal       TEXT NOT NULL,
            numero_compte TEXT NOT NULL,
            libelle       TEXT,
            created_at    TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at    TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE(code_vendeur, codification)
        )
        """
    )
    conn.executemany(
        "INSERT OR IGNORE INTO compta_releves_factor "
        "(code_vendeur, codification, journal, numero_compte, libelle) VALUES (?,?,?,?,?)",
        RELEVES,
    )
    conn.commit()
