"""API de rattachement — relier un dossier ou un départ aux pièces de RVGI.

Le sélecteur de commandes du planning et le sélecteur de BL de MyExpé parlent
tous les deux à ces routes. Elles lisent le miroir de RVGI en lecture seule et
écrivent uniquement dans `rvgi_rattachements`, côté MySifa.

Rien ne repart vers l'ERP. Le sens d'écriture reste unique : RVGI est la
source, MySifa rattache ce qu'il fabrique et ce qu'il expédie à ce qu'il y lit.
"""

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from config import ROLES_ERP
from database import get_db
from app.services import rvgi_rattachement as ratt
from services.auth_service import get_current_user

router = APIRouter(prefix="/api/rvgi", tags=["rvgi"])


def require_admin(request: Request) -> dict:
    """Lecture du miroir et rattachement — `ROLES_ERP`.

    Le nom est conservé pour ne pas toucher aux quinze appels du fichier, mais
    le périmètre est celui de l'ERP : l'expédition en fait partie depuis le
    31/08/2026. Un expéditeur qui saisit un BL sans pouvoir le rattacher écrit
    un numéro que rien ne relie à la commande — c'est le lien de traçabilité
    qui se perd, pas juste un confort de saisie.
    """
    user = get_current_user(request)
    if (user.get("role") or "") not in ROLES_ERP:
        raise HTTPException(
            status_code=403, detail="Accès réservé aux lecteurs de l'ERP"
        )
    return user


# ── Modèles d'entrée ─────────────────────────────────────────────────────────

class LigneChoisie(BaseModel):
    numero: str = Field(..., max_length=40)
    ligne: Optional[int] = Field(None, ge=0, le=99999)
    qte: Optional[float] = None
    confirme: bool = False
    vu_qte: Optional[float] = None
    vu_article: Optional[str] = Field(None, max_length=120)
    vu_client: Optional[str] = Field(None, max_length=160)
    note: Optional[str] = Field(None, max_length=300)


class Rattachement(BaseModel):
    objet: str = Field(..., max_length=12)
    objet_id: int = Field(..., ge=1)
    # Absente, la nature de pièce est celle que l'objet porte nativement —
    # commande pour un dossier, BL pour un départ. Un départ peut aussi
    # rattacher des lignes de commande : il le dit alors explicitement.
    piece: Optional[str] = Field(None, max_length=12)
    lignes: List[LigneChoisie] = Field(default_factory=list)
    # « Je ne trouve pas ma commande » et « production sans commande » sont des
    # réponses légitimes, pas des échecs. Elles s'enregistrent explicitement.
    etat: Optional[str] = Field(None, max_length=20)


# Les valeurs autorisées sont vérifiées à la main plutôt qu'avec `pattern=` :
# la syntaxe a changé entre pydantic v1 (`regex`) et v2 (`pattern`), et une
# route qui ne se charge pas est un 500 au démarrage, pas un message clair.
ETATS_FORCABLES = ("a_rattacher", "hors_commande")


def _valeurs(champs: Any) -> Dict[str, Any]:
    """Le dict d'un modèle, que l'on soit en pydantic v1 ou v2."""
    if hasattr(champs, "model_dump"):
        return champs.model_dump()
    return champs.dict()


# Comment chaque objet se nomme à l'écran, et où lire sa référence lisible et
# sa date. Le reste (table d'accueil, nature de pièce) vient de ratt.ACCUEIL :
# une seule source, sinon les deux divergent au premier objet ajouté.
LIBELLES = {"dossier": "dossier", "depart": "départ", "of": "OF"}
COLONNES_LISTE = {
    "dossier": ("reference", "created_at"),
    "depart":  ("no_bl",     "created_at"),
    "of":      ("of_numero", "date_import"),
}


def _piece_de(objet: str, demandee: Optional[str] = None) -> str:
    """La nature de pièce à traiter, vérifiée contre ce que l'objet autorise."""
    if not demandee:
        return ratt.piece_native(objet)
    permises = ratt.pieces_de(objet)
    if demandee not in permises:
        raise HTTPException(
            status_code=400,
            detail="Un %s ne rattache pas de %s." % (LIBELLES.get(objet, objet), demandee),
        )
    return demandee


def _table_de(objet: str) -> str:
    return ratt.ACCUEIL[objet][0]


def _existe(conn, objet: str, objet_id: int) -> None:
    table = _table_de(objet)
    row = conn.execute('SELECT id FROM "%s" WHERE id=?' % table, (objet_id,)).fetchone()
    if row is None:
        raise HTTPException(
            status_code=404,
            detail="Ce %s n'existe pas." % LIBELLES.get(objet, objet),
        )


# ── Recherche de pièces ──────────────────────────────────────────────────────

@router.get("/commandes")
def rvgi_commandes(
    request: Request,
    q: str = Query("", max_length=120),
    ouvertes: int = Query(1, ge=0, le=1),
    limite: int = Query(ratt.LIMITE_RECHERCHE, ge=1, le=100),
    dossiers: str = Query("", max_length=400),
):
    """Commandes candidates pour un dossier, avec ce qui leur est déjà rattaché.

    Cherche sur le numéro, le client, la référence article et la désignation :
    c'est ce qu'un planificateur a sous les yeux quand il ouvre un dossier.

    `dossiers` : « 128,145 », les dossiers de fabrication que l'écran a déjà
    sous la main — ceux d'un départ en cours de saisie. Leurs commandes
    remontent en tête et s'affichent avant toute recherche : l'expéditeur
    n'a pas à retaper un numéro que MySifa connaît déjà. Rien n'est coché pour
    autant, parce que ce qui monte réellement dans le camion, c'est lui qui le
    sait.
    """
    require_admin(request)
    ids: List[int] = []
    for bout in (dossiers or "").split(","):
        bout = bout.strip()
        if bout.isdigit():
            ids.append(int(bout))
    suggeres: List[str] = []
    if ids:
        with get_db() as conn:
            suggeres = [r["numero"] for r in conn.execute(
                "SELECT DISTINCT numero FROM rvgi_rattachements "
                "WHERE objet='dossier' AND piece='commande' AND objet_id IN (%s) "
                "ORDER BY CAST(numero AS INTEGER) DESC" % ",".join("?" * len(ids[:40])),
                ids[:40],
            )]
    try:
        groupes = ratt.chercher_commandes(q, limite=limite,
                                          ouvertes_seulement=bool(ouvertes),
                                          numeros_suggeres=suggeres)
        manque = ratt.commandes_introuvables(q, [g["numero"] for g in groupes],
                                             ouvertes_seulement=bool(ouvertes))
    except FileNotFoundError as e:
        raise HTTPException(status_code=503, detail=str(e))
    with get_db() as conn:
        groupes = ratt.enrichir_avec_rattachements(conn, "commande", groupes)
    return {"pieces": groupes, "commandes_des_dossiers": suggeres,
            "introuvables": manque["introuvables"], "soldees": manque["soldees"],
            "miroir": _fraicheur()}


@router.get("/commande")
def rvgi_commande(request: Request, numero: str = Query("", max_length=40)):
    """L'entête d'une commande, pour préremplir un départ depuis son ARC.

    Renvoie toujours 200 : « pas trouvée » n'est pas une erreur mais une
    réponse — l'écran continue de saisir à la main sans afficher de rouge.
    """
    require_admin(request)
    num = str(numero or "").strip()
    if not num:
        return {"trouve": False, "commande": None}
    try:
        entete = ratt.entete_commande(num)
    except Exception:
        # Miroir absent ou illisible : l'écran doit rester utilisable.
        return {"trouve": False, "commande": None, "miroir": False}
    return {"trouve": entete is not None, "commande": entete}


@router.get("/livraisons")
def rvgi_livraisons(
    request: Request,
    q: str = Query("", max_length=120),
    dossier_id: Optional[int] = Query(None, ge=1),
    limite: int = Query(ratt.LIMITE_RECHERCHE, ge=1, le=100),
):
    """Bons de livraison candidats pour un départ.

    `dossier_id` : le dossier expédié. RVGI porte déjà le lien entre une ligne
    de BL et sa ligne de commande, donc les BL des commandes de ce dossier
    remontent en tête — sans que l'expéditionnaire ait à les chercher.
    """
    require_admin(request)
    numeros: List[str] = []
    if dossier_id:
        with get_db() as conn:
            numeros = [r["numero"] for r in conn.execute(
                "SELECT DISTINCT numero FROM rvgi_rattachements "
                "WHERE objet='dossier' AND objet_id=? AND piece='commande'",
                (dossier_id,),
            )]
    try:
        groupes = ratt.chercher_livraisons(q, numeros_commande=numeros, limite=limite)
    except FileNotFoundError as e:
        raise HTTPException(status_code=503, detail=str(e))
    with get_db() as conn:
        groupes = ratt.enrichir_avec_rattachements(conn, "livraison", groupes)
    return {"pieces": groupes, "commandes_du_dossier": numeros, "miroir": _fraicheur()}


@router.get("/receptions")
def rvgi_receptions(
    request: Request,
    q: str = Query("", max_length=120),
    depuis: str = Query("", max_length=10),
    limite: int = Query(20, ge=1, le=60),
):
    """Les réceptions de RVGI, pour préremplir celles de MyStock.

    Une réception se cherche comme le magasinier la lit sur le camion : le n°
    de BL du fournisseur, le n° de commande, le nom du fournisseur, ou la
    désignation d'un article. Chaque groupe rend ses lignes avec, quand MySifa
    les connaît, la matière ou le produit fini correspondant — et le dit
    quand il ne les connaît pas.
    """
    require_admin(request)
    from app.services import rvgi_receptions as rec
    try:
        with get_db() as conn:
            groupes = rec.chercher(conn, q, limite=limite, depuis=depuis)
    except FileNotFoundError as e:
        raise HTTPException(status_code=503, detail=str(e))
    return {"receptions": groupes, "miroir": _fraicheur()}


def _fraicheur() -> Dict[str, Any]:
    """L'heure du miroir, pour que l'écran puisse dire ce qu'il ne sait pas."""
    from app.services import erp_mirror as miroir
    try:
        m = miroir.meta()
        return {"present": m["present"], "releve_le": m.get("releve_le")}
    except Exception:
        return {"present": False, "releve_le": None}


# ── Lecture et écriture d'un rattachement ────────────────────────────────────

@router.get("/rattachements/{objet}/{objet_id}")
def rvgi_lire(objet: str, objet_id: int, request: Request,
              piece: Optional[str] = Query(None, max_length=12)):
    """Ce qui est rattaché à un objet, et l'état qui en découle.

    `piece` restreint à une nature. Elle change aussi l'état rendu : pour la
    pièce native, c'est la colonne `rvgi_etat` de l'objet qui fait foi ; pour
    une pièce secondaire — les lignes de commande d'un départ — l'état se
    déduit des rattachements eux-mêmes, puisque aucune colonne ne le porte.
    """
    require_admin(request)
    if objet not in ratt.OBJETS:
        raise HTTPException(status_code=400, detail="Objet inconnu.")
    piece = _piece_de(objet, piece) if piece else None
    with get_db() as conn:
        _existe(conn, objet, objet_id)
        lignes = ratt.lister(conn, objet, objet_id, piece=piece)
        table = _table_de(objet)
        row = conn.execute(
            'SELECT rvgi_etat, rvgi_maj_le FROM "%s" WHERE id=?' % table, (objet_id,)
        ).fetchone()
    if piece and piece != ratt.piece_native(objet):
        etat = ratt.etat_de_rattachements(lignes)
    else:
        etat = (row["rvgi_etat"] if row else None)
    return {
        "objet": objet, "objet_id": objet_id, "piece": piece,
        "etat": etat,
        "maj_le": (row["rvgi_maj_le"] if row else None),
        "rattachements": lignes,
    }


@router.post("/rattachements")
def rvgi_enregistrer(corps: Rattachement, request: Request):
    """Remplace les rattachements d'un dossier ou d'un départ.

    Remplacement complet, pas fusion : l'écran envoie l'état voulu. C'est ce
    qui permet de retirer une ligne, et ce qui évite qu'un aller-retour dans
    l'interface laisse des rattachements fantômes.

    Le remplacement porte sur UNE nature de pièce. Enregistrer les lignes de
    commande d'un départ ne touche donc pas à ses bons de livraison, et
    réciproquement : les deux champs de l'écran s'enregistrent séparément.
    """
    user = require_admin(request)
    nom = (user.get("nom") or user.get("email") or "") if isinstance(user, dict) else ""
    if corps.objet not in ratt.OBJETS:
        raise HTTPException(status_code=400, detail="Objet inconnu.")
    if corps.etat and corps.etat not in ETATS_FORCABLES:
        raise HTTPException(status_code=400, detail="État inconnu.")
    piece = _piece_de(corps.objet, corps.piece)
    with get_db() as conn:
        _existe(conn, corps.objet, corps.objet_id)
        try:
            res = ratt.enregistrer(
                conn, corps.objet, corps.objet_id, piece,
                [_valeurs(l) for l in corps.lignes], nom, etat_objet=corps.etat,
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        conn.commit()
        lignes = ratt.lister(conn, corps.objet, corps.objet_id, piece=piece)
    return {**res, "rattachements": lignes}


@router.get("/reference")
def rvgi_reference(
    request: Request,
    numeros: str = Query("", max_length=400),
    lignes: str = Query("", max_length=800),
    dossier_id: Optional[int] = Query(None, ge=1),
):
    """La référence de dossier proposée pour une sélection.

    `numeros` : « 9932128,9932129 ». `lignes` : « 9932128:1,9932128:2 ».
    Le client n'invente pas la règle de nommage — elle vit au même endroit que
    tout le reste, et changera sans qu'on touche aux écrans.
    """
    require_admin(request)
    choix: List[Dict[str, Any]] = []
    for bout in (lignes or "").split(","):
        bout = bout.strip()
        if not bout:
            continue
        num, _, lg = bout.partition(":")
        try:
            choix.append({"numero": num.strip(), "ligne": int(lg) if lg.strip() else None})
        except ValueError:
            continue
    for num in (numeros or "").split(","):
        num = num.strip()
        if num and not any(c["numero"] == num for c in choix):
            choix.append({"numero": num, "ligne": None})
    if not choix:
        return {"reference": "", "reliquat": False}

    # Combien de lignes de PRODUIT chaque commande porte dans RVGI : sans ça,
    # on écrirait « 9932128/L1-6 » là où « 9932128 » suffit. Les lignes de
    # frais (outils, cliché) ne comptent ni dans ce total ni dans le numéro.
    totaux: Dict[str, int] = {}
    produits = None
    try:
        from app.services import erp_mirror as miroir
        with miroir.get_erp_db() as c:
            if "cde_ligne" in miroir.tables_presentes(c):
                produits, totaux = ratt.lignes_de_produit(c, [c2["numero"] for c2 in choix])
    except FileNotFoundError:
        pass
    if produits is not None:
        nommees = [c2 for c2 in choix
                   if c2["ligne"] is None or (c2["numero"], c2["ligne"]) in produits]
        # Que des lignes de frais cochées : on garde la sélection telle quelle
        # plutôt que de ne rien proposer.
        if nommees:
            choix = nommees

    with get_db() as conn:
        reliquat = ratt.deja_couvertes(
            conn, choix, "commande",
            sauf=("dossier", dossier_id) if dossier_id else None,
        )
    return {
        "reference": ratt.proposer_reference(choix, totaux, reliquat=reliquat),
        "reliquat": reliquat,
    }


# ── La liste « à rattacher » ─────────────────────────────────────────────────

@router.get("/a-rattacher")
def rvgi_a_rattacher(
    request: Request,
    objet: str = Query("dossier", max_length=12),
    limite: int = Query(200, ge=1, le=1000),
):
    """Ce qui attend un arbitrage humain.

    Un dossier sans commande, ou dont le numéro n'a jamais été retrouvé dans
    le miroir. Sans cette liste, « je ne trouve pas » deviendrait la réponse
    par défaut et le rattachement ne servirait à rien.
    """
    require_admin(request)
    if objet not in ratt.OBJETS:
        raise HTTPException(status_code=400, detail="Objet inconnu.")
    table = _table_de(objet)
    ref, date_col = COLONNES_LISTE[objet]
    with get_db() as conn:
        rows = conn.execute(
            'SELECT id, "%s" AS ref, rvgi_etat, rvgi_maj_le, "%s" AS created_at '
            'FROM "%s" WHERE COALESCE(rvgi_etat, \'a_rattacher\') IN '
            "('a_rattacher','a_verifier') ORDER BY COALESCE(\"%s\",'') DESC LIMIT ?"
            % (ref, date_col, table, date_col), (limite,),
        ).fetchall()
    return {"objet": objet, "total": len(rows), "lignes": [dict(r) for r in rows]}


@router.post("/reprendre")
def rvgi_reprendre(request: Request):
    """Confirme les rattachements « à vérifier » que le miroir connaît enfin.

    Appelée après chaque import du miroir. Peut aussi se déclencher à la main
    depuis la liste « à rattacher », quand on vient de synchroniser.
    """
    require_admin(request)
    with get_db() as conn:
        res = ratt.reprendre_apres_synchro(conn)
        conn.commit()
    return res


@router.post("/produits/synchroniser")
def rvgi_produits_synchroniser(request: Request):
    """Crée dans MyStock les articles RVGI commandés qui y manquent.

    Tourne seule après chaque import du miroir ; ce bouton sert à ne pas
    attendre la synchro suivante. Les produits existants sont liés, jamais
    réécrits.
    """
    user = require_admin(request)
    from app.services import erp_mirror as miroir
    from app.services import rvgi_produits
    from app.services.audit_service import log_action

    if not miroir.miroir_present():
        raise HTTPException(status_code=503, detail="Miroir RVGI absent — lancer la synchro.")
    with get_db() as conn, miroir.get_erp_db() as erp:
        res = rvgi_produits.synchroniser(conn, erp)
        conn.commit()
    log_action(
        user=user, action="SYNC", module="stock",
        objet="Produits enrichis depuis RVGI : %d créé(s), %d lié(s)"
              % (res["crees"], res["lies"]),
        detail={k: res[k] for k in ("crees", "lies", "nb_conflits")},
        request=request,
    )
    return res


# ── Articles ─────────────────────────────────────────────────────────────────

@router.get("/articles")
def rvgi_articles(
    request: Request,
    q: str = Query("", max_length=120),
    limite: int = Query(ratt.LIMITE_RECHERCHE, ge=1, le=100),
):
    """Articles de RVGI candidats pour une fiche technique.

    Sert le sélecteur d'article de la fiche : c'est le lien qui rattache un
    produit fabriqué à l'article que l'ERP facture.
    """
    require_admin(request)
    lignes = ratt.chercher_articles(q, limite)
    return {"total": len(lignes), "articles": lignes}


@router.get("/article/{code1}/{code2}")
def rvgi_article(code1: str, code2: str, request: Request):
    """Un article et ce que RVGI sait de sa fabrication, pour pré-remplir.

    404 si l'article n'existe pas dans le miroir : mieux vaut le dire que
    laisser croire à une fiche vide.
    """
    require_admin(request)
    a = ratt.article(code1, code2)
    if not a:
        raise HTTPException(status_code=404, detail="Article inconnu du miroir RVGI.")
    return a


@router.get("/article/{code1}/{code2}/fiche")
def rvgi_article_fiche(code1: str, code2: str, request: Request):
    """Ce que RVGI sait dire d'une fiche technique pour cet article.

    Sert le bouton « Reprendre les données RVGI » de la fiche : cinq tables
    jointes en un appel, avec la provenance de chaque champ. L'écran affiche
    cette provenance — une fiche technique fausse ne se voit pas à l'écran,
    elle sort à l'inventaire, et celui qui valide doit savoir ce qu'il valide.
    """
    require_admin(request)
    from app.services.rvgi_article_fiche import prefill_fiche
    res = prefill_fiche(code1, code2)
    if not res:
        raise HTTPException(status_code=404, detail="Article inconnu du miroir RVGI.")
    return res


@router.get("/article/{code1}/{code2}/of")
def rvgi_article_of(code1: str, code2: str, request: Request):
    """Ce que RVGI sait dire d'un OF pour cet article.

    Appelée quand l'ADV rattache une commande à un OF : la ligne de commande
    porte un article, et l'article porte la moitié de l'OF — machine, laize,
    matière, adhésif, outillage, conditionnement. Ce qui reste à saisir, ce
    sont les quantités et les réglages du jour.
    """
    require_admin(request)
    from app.services.rvgi_article_fiche import prefill_of
    res = prefill_of(code1, code2)
    if not res:
        raise HTTPException(status_code=404, detail="Article inconnu du miroir RVGI.")
    return res
