"""
Vue en direct de la Cohésio 2 : deux corrections du seed
`machine_variables_affichage`, relevées par Eugène le 17/12/2026.

- « Festoon » est l'accumulateur de bande (à festons), pas un « festonneur » :
  les libellés deviennent « … de l'accumulateur ».
- `iAutomaticCutsCount_mmi` (« Coupes automatiques ») compte les levées : la
  tourelle coupe une fois par levée, tous les fronts à la fois. Son unité
  devient « levées » ; le journal y lit le nombre de levées d'un dossier, et
  les bobines = levées × fronts de la fiche technique.

Garde-fou : seuls les libellés encore identiques au seed et une unité encore
vide sont réécrits. Ce qui a été changé dans Paramètres reste tel quel.
"""

NOM = "machine_variables_accumulateur_levees"
DEPEND = ["machine_variables_affichage"]

_LIBELLES = {
    "Position du festonneur": "Position de l'accumulateur",
    "Pression du festonneur": "Pression de l'accumulateur",
    "Chariot du festonneur en butée basse": "Chariot de l'accumulateur en butée basse",
    "Chariot du festonneur en butée haute": "Chariot de l'accumulateur en butée haute",
    "Circuit de sécurité zone festonneur": "Circuit de sécurité zone accumulateur",
    "Porte avant du festonneur ouverte": "Porte avant de l'accumulateur ouverte",
    "Porte gauche du festonneur ouverte": "Porte gauche de l'accumulateur ouverte",
    "Porte droite du festonneur ouverte": "Porte droite de l'accumulateur ouverte",
}


def appliquer(conn):
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if "machine_variables" not in tables:
        return
    for ancien, nouveau in _LIBELLES.items():
        conn.execute("UPDATE machine_variables SET libelle = ? WHERE libelle = ?", (nouveau, ancien))
    conn.execute(
        "UPDATE machine_variables SET unite = 'levées' "
        "WHERE nom = 'iAutomaticCutsCount_mmi' AND role = 'compteur' AND COALESCE(unite, '') = ''"
    )
    conn.commit()
