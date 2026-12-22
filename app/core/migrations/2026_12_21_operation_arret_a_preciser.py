"""
Code opération « Arrêt à préciser » (49 par défaut, MACHINE_CODE_ARRET_A_PRECISER).

Demande du 21/12/2026 : sur une machine qui a une source automate, l'arrêt
détecté s'écrit seul dans la saisie de production, et le conducteur en donne
la cause après coup. Ce code porte l'arrêt en attendant : catégorie « arret »
(le temps est compté comme un arrêt partout), mais le journal de marche et le
TRS le tiennent pour « à saisir » tant que la cause n'a pas remplacé le code.

Seed idempotent : un code déjà présent (renommé dans Paramètres) n'est pas
touché.

Étude : `docs/donnees-machine-opcua.md`.
"""

from datetime import datetime

NOM = "operation_arret_a_preciser"


def appliquer(conn):
    from config import MACHINE_CODE_ARRET_A_PRECISER
    existe = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='operation_codes'").fetchone()
    if not existe:
        return
    conn.execute(
        "INSERT OR IGNORE INTO operation_codes (code, severity, label, category, required, updated_at) "
        "VALUES (?, 'attention', 'Arrêt à préciser', 'arret', 0, ?)",
        (MACHINE_CODE_ARRET_A_PRECISER, datetime.now().strftime("%Y-%m-%dT%H:%M:%S")))
    conn.commit()
    # Pas de refresh_operations_cache() ici : il rouvre la base par get_db(),
    # qui relance les migrations et attend un verrou déjà pris. Le démarrage
    # recharge ce référentiel juste après (fin de app/core/database.py).
