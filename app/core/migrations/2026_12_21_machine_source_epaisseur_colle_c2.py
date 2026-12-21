"""
Déclare la 2e source machine de la Cohésio 2 : la station de contrôle
d'épaisseur de colle.

Un Raspberry Pi (192.168.100.189) sous Node-RED lit un capteur 4-20 mA et
affiche l'épaisseur de colle, le courant, une cible, un état et un historique
départs/arrêts (dashboard ouvert sur :1880). Contrairement à l'enrouleur OPC UA,
cette source **pousse** elle-même ses valeurs vers /api/bridge/machine/signaux
(protocole 'http') : elle n'est pas interrogée par le collecteur Windows, le
GET /config ne la concerne pas, et son `intervalle_ms` est sans objet (0).

Ce fichier ne crée que l'entrée de référentiel ; les variables (epaisseur_mm,
courant_ma, cible_mm, etat, process) se déclarent au premier envoi de Node-RED,
puis se qualifient dans Paramètres. Les valeurs vont dans les bases machine
séparées, jamais dans production.db.

Sur une base sans la Cohésio 2 (code 'C2'), rien n'est créé. Rejouable : on ne
crée pas de doublon si la source existe déjà (la contrainte UNIQUE laisse passer
deux `espace` NULL, donc on vérifie à la main).
"""

NOM = "machine_source_epaisseur_colle_c2"
DEPEND = ["machine_signaux_referentiel"]

_ADRESSE = "http://192.168.100.189:1880"


def appliquer(conn):
    m = conn.execute("SELECT id FROM machines WHERE code = 'C2'").fetchone()
    if not m:
        print(f"[MySifa] migration {NOM} : machine C2 absente, source non créée.")
        return
    machine_id = m[0]

    deja = conn.execute(
        "SELECT 1 FROM machine_sources "
        "WHERE machine_id = ? AND adresse = ? AND COALESCE(espace, '') = ''",
        (machine_id, _ADRESSE),
    ).fetchone()
    if deja:
        print(f"[MySifa] migration {NOM} : source déjà présente, rien à faire.")
        return

    conn.execute(
        "INSERT INTO machine_sources "
        "(machine_id, libelle, protocole, adresse, espace, intervalle_ms, actif) "
        "VALUES (?, 'Contrôle épaisseur de colle', 'http', ?, NULL, 0, 1)",
        (machine_id, _ADRESSE),
    )
    conn.commit()
    print(f"[MySifa] migration {NOM} : 1 source seedée (Cohésio 2).")
