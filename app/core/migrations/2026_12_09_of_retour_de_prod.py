"""
Retour de prod de l'OF : consommations réelles et case « Terminé ».

Dans Access, à la fin d'un dossier, l'ADV recopie sur l'OF ce qui a
réellement été produit (colonne verte « Consommation » : `consommation_…` de
`t_of`), puis coche « Terminé » (`t_of.terminé`). Dans MySifa, ces cases
n'étaient que des cases libres repérées par leur position sur la feuille
(`cases_libres`, « c485_88 ») : MySifa ne savait pas que c'étaient des
consommations, ni la case « Terminé » (5 points de large, impossible à viser).

Mêmes noms qu'Access, en texte comme dans Access. `termine` est coché par
l'ADV elle-même quand elle a fait ses saisies (décision du 09/12/2026) : il
ne suit pas le planning, dont la fin de production ne dit pas que le retour
est saisi.

Reprise : ce qui avait déjà été saisi dans les cases libres de la colonne
verte passe dans les colonnes (OF « Marché 785 », 09/12/2026) et quitte
`cases_libres`.
"""

import json

NOM = "of_retour_de_prod"

COLONNES = (
    ("consommation_quantite", "TEXT"),
    ("consommation_quantite_bobines", "TEXT"),
    ("consommation_metrage_necessaire", "TEXT"),
    ("consommation_mandrins", "TEXT"),
    ("consommation_cartons", "TEXT"),
    ("consommation_autre_carton", "TEXT"),
    ("consommation_tubes", "TEXT"),
    ("termine", "INTEGER NOT NULL DEFAULT 0"),
    ("termine_par", "TEXT"),
    ("termine_le", "TEXT"),
)

# Clé de la case libre (coin du cadre du modèle) → colonne. Relevé sur
# data/of_modele_cadres.json : la colonne verte, de haut en bas.
CASES_LIBRES = {
    "c485_88": "consommation_quantite",
    "c485_105": "consommation_quantite_bobines",
    "c482_145": "consommation_metrage_necessaire",
    "c485_236": "consommation_cartons",
    "c485_251": "consommation_autre_carton",
    "c485_265": "consommation_mandrins",
    "c485_280": "consommation_tubes",
}


def appliquer(conn):
    cols = {r[1] for r in conn.execute("PRAGMA table_info(of_imports)").fetchall()}
    for col, typ in COLONNES:
        if col not in cols:
            conn.execute("ALTER TABLE of_imports ADD COLUMN %s %s" % (col, typ))

    repris = 0
    lignes = conn.execute(
        "SELECT id, cases_libres FROM of_imports "
        "WHERE cases_libres IS NOT NULL AND TRIM(cases_libres) NOT IN ('', '{}')"
    ).fetchall()
    for of_id, brut in lignes:
        try:
            libres = json.loads(brut) or {}
        except (TypeError, ValueError):
            continue
        if not isinstance(libres, dict):
            continue
        valeurs = {}
        for cle, col in CASES_LIBRES.items():
            v = libres.pop(cle, None)
            if v is not None and str(v).strip():
                valeurs[col] = str(v).strip()
        if not valeurs:
            continue
        sets = ", ".join("%s = COALESCE(NULLIF(TRIM(%s), ''), ?)" % (c, c) for c in valeurs)
        conn.execute(
            "UPDATE of_imports SET %s, cases_libres = ? WHERE id = ?" % sets,
            list(valeurs.values()) + [json.dumps(libres, ensure_ascii=False) if libres else None, of_id],
        )
        repris += 1
    conn.commit()
    if repris:
        print(f"[MySifa] migration {NOM} : {repris} OF repris depuis les cases libres.")
