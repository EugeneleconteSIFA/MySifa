"""
Postes au statut manuel : le statut d'un dossier ne change qu'a la main.

Sans statut force, le planning deduit le statut des dates prevues : un dossier
en attente dont le debut prevu est passe s'affiche « en cours », et un dossier
en cours dont la fin prevue est passee passe « termine ». Sur un poste qui a des
saisies de production, le code 01 / 89 force le statut et corrige la deduction.
Le DSI n'en a pas : ses dossiers se verrouillaient seuls a leur date prevue et
ne se repositionnaient plus (demande d'Eugene du 30/11/2026).

Un poste coche ici garde le statut enregistre, sans deduction par les dates,
sans passage automatique en termine, et sans cloture a la fin prevue : la
cloture (et le destockage qui la suit) se fait en passant le dossier
« Termine » a la main. Propriete du poste, dans Parametres -> Machines.

Seed SIFA : le DSI, qui perd du meme coup la cloture a la fin prevue.
"""

NOM = "machines_statut_manuel"

CODES_SIFA = ("DSI",)


def appliquer(conn):
    cols = {r[1] for r in conn.execute("PRAGMA table_info(machines)").fetchall()}
    if not cols:
        return  # table absente sur cette base (harnais de test)
    if "statut_manuel" not in cols:
        conn.execute(
            "ALTER TABLE machines ADD COLUMN statut_manuel INTEGER NOT NULL DEFAULT 0"
        )
    n = 0
    for code in CODES_SIFA:
        cur = conn.execute(
            "UPDATE machines SET statut_manuel = 1 "
            "WHERE UPPER(TRIM(COALESCE(code, ''))) = ? AND COALESCE(statut_manuel, 0) = 0",
            (code,),
        )
        n += cur.rowcount or 0
        if "cloture_fin_prevue" in cols:
            conn.execute(
                "UPDATE machines SET cloture_fin_prevue = 0 "
                "WHERE UPPER(TRIM(COALESCE(code, ''))) = ?",
                (code,),
            )
    conn.commit()
    print(f"[MySifa] migration machines_statut_manuel : {n} poste(s) au statut manuel.")
