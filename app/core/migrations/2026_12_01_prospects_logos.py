"""
MyAO › Prospects — logo de chaque entreprise.

* `prospects.logo_fichier` : nom du fichier dans data/uploads/prospects_logos/
  (servi par MySifa, jamais par un service tiers).
* `prospects.logo_source` : `auto` (récupéré sur le site), `manuel`
  (envoyé à la main, jamais remplacé automatiquement), `absent` (rien
  trouvé sur le site), `retire` (retiré à la main, plus de récupération
  automatique). NULL = pas encore cherché : le rattrapage le prendra.
* `prospects.logo_le` : date de la dernière tentative (sert aussi à
  invalider le cache du navigateur).
"""

NOM = "prospects_logos"
DEPEND = ["prospects_fournisseurs"]


def appliquer(conn):
    cols = {r[1] for r in conn.execute("PRAGMA table_info(prospects)")}
    for nom in ("logo_fichier", "logo_source", "logo_le"):
        if nom not in cols:
            conn.execute(f"ALTER TABLE prospects ADD COLUMN {nom} TEXT")
    conn.commit()
