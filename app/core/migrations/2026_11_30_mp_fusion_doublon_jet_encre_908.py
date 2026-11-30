"""
Fusion d'un doublon de matière : « Papier jet d'encre mat adh. 908 B700-476 »
dans « Papier jet d'encre mat adhésif enlevable ».

Le 29/10/2026, à la relecture d'un déstockage, une fiche a été créée sous le
libellé TECHNIQUE de l'article Rheno (réf. VPF 1393299 908 B700-476), alors que
la matière existait déjà sous son libellé commercial, avec ce même article en
variante principale. Le texte de la fiche technique a été rattaché à la fiche
neuve : deux dossiers ont ensuite déstocké sur un stock vide, et leur
correction du 30/11 y a laissé +2,92 bobines qui n'ont jamais existé (défaut
corrigé dans le même lot, cf. `rendre_au_plus`).

Ce que fait la migration, selon la règle de la reprise d'octobre : on garde
les ids, on désactive le doublon, son stock est remis à zéro avec une trace,
rien n'est supprimé.
- le rattachement « texte de fiche → matière » passe sur la bonne fiche :
  le prochain dossier qui porte ce texte y déstockera ;
- le stock du doublon est remis à zéro par un ajustement par laize ;
- la fiche doublon est désactivée.

Ne fait rien si l'une des deux fiches n'est pas celle attendue (référence
vérifiée) : une autre base, ou une fiche renommée entre-temps.
"""

NOM = "mp_fusion_doublon_jet_encre_908"

_DOUBLON = (262, "Papier jet d'encre mat adh. 908 B700-476")
_CIBLE = (131, "Papier jet d'encre mat adhésif enlevable")
_AUTEUR = "Fusion doublon 30/11/2026"


def _fiche(conn, mid, reference):
    r = conn.execute(
        "SELECT id, actif FROM matieres_premieres WHERE id=? AND TRIM(reference)=?",
        (mid, reference),
    ).fetchone()
    return r


def appliquer(conn):
    doublon = _fiche(conn, *_DOUBLON)
    cible = _fiche(conn, *_CIBLE)
    if not doublon or not cible:
        print(f"[MySifa] migration {NOM} : fiches attendues absentes, rien à faire.")
        return
    did, cid = _DOUBLON[0], _CIBLE[0]

    remap = conn.execute(
        "UPDATE mp_fiche_mapping SET matiere_id=?, "
        "notes=TRIM(COALESCE(notes,'') || ' Repointé depuis la fiche doublon %d le 30/11/2026.'), "
        "updated_at=strftime('%%Y-%%m-%%dT%%H:%%M:%%S','now','localtime') "
        "WHERE matiere_id=?" % did,
        (cid, did),
    ).rowcount

    remis = 0
    for r in conn.execute(
        "SELECT laize_id, quantite FROM mp_stock_laize WHERE matiere_id=?", (did,)
    ).fetchall():
        avant = float(r[1] or 0)
        if abs(avant) < 1e-9:
            continue
        conn.execute(
            """INSERT INTO mp_mouvements (
                   matiere_id, type_mouvement, quantite, quantite_avant, quantite_apres,
                   note, created_at, created_by_name, laize_id
               ) VALUES (?, 'ajustement', ?, ?, 0,
                         ?, strftime('%Y-%m-%dT%H:%M:%S','now','localtime'), ?, ?)""",
            (did, abs(avant), avant,
             "Fiche doublon fusionnée dans la matière %d : stock sans réalité "
             "physique remis à zéro (corrections de déstockage sur stock vide)." % cid,
             _AUTEUR, r[0]),
        )
        conn.execute(
            "UPDATE mp_stock_laize SET quantite=0, "
            "updated_at=strftime('%Y-%m-%dT%H:%M:%S','now','localtime'), updated_by_name=? "
            "WHERE matiere_id=? AND laize_id=?",
            (_AUTEUR, did, r[0]),
        )
        remis += 1
    conn.execute(
        "UPDATE mp_stock SET quantite=0, "
        "updated_at=strftime('%Y-%m-%dT%H:%M:%S','now','localtime'), updated_by_name=? "
        "WHERE matiere_id=?",
        (_AUTEUR, did),
    )

    conn.execute(
        "UPDATE matieres_premieres SET actif=0, "
        "updated_at=strftime('%Y-%m-%dT%H:%M:%S','now','localtime') WHERE id=?",
        (did,),
    )
    conn.commit()
    print(f"[MySifa] migration {NOM} : {remap} rattachement(s) repointé(s), "
          f"{remis} laize(s) remise(s) à zéro, fiche {did} désactivée.")
