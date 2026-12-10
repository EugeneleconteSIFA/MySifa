"""
Contrôle produit dans le panneau fixe de la saisie prod (10/12/2026).

L'« Inspection des produits finis » (alerte périodique de MyMaintenance)
quitte la fenêtre flottante pour la colonne fixe à droite de la saisie prod
(placement « panneau »), toutes les 45 minutes. L'intervalle reste réglable
(MyMaintenance, ou le panneau même).

Son questionnaire reprend la fiche « Contrôles qualité en production »
affichée aux postes (procédure machine, 3 pages) :

- Tests visuels, tous les fronts : centrage, sens d'enroulement, impression,
  empreinte de découpe, pas entre étiquettes, perforation, bobine finie.
  Validés d'un seul geste (« Tests visuels réalisés ») ; le conducteur ne
  touche une ligne que pour signaler un défaut ;
- Tests techniques, plusieurs fronts : grammage de colle (la pesée par front
  existante), grammage papier, release (existant), tenue d'encre, tack ;
- Échantillon rangé dans le dossier de production.

Chaque ligne porte en aide le « comment faire » de la fiche. Les questions
existantes gardent leur identifiant : l'historique des validations passées
se lit comme avant (photo du questionnaire). Aucune question existante n'est
retirée : celles que la fiche ne cite pas passent en fin de liste.

Rejouable : une alerte qui a déjà un test visuel n'est pas retouchée.
"""

import json

from app.services.alertes_questionnaire import nouvel_id

NOM = "controle_produit_panneau"
DEPEND = ["alertes_questionnaire_photo"]

INTERVALLE_MINUTES = 45

DESCRIPTION = ("En début, milieu et fin de production. Un écart constaté : "
               "arrêter la machine et prévenir un responsable de production.")

# (libellé, aide, libellés déjà en base qui désignent la même question)
VISUELS = (
    ("Centrage",
     "Comparer à l'échantillon validé du dossier : marges égales de chaque côté de l'étiquette sur le support.",
     ("centrage", "centrage étiquette", "centrage etiquette")),
    ("Sens d'enroulement",
     "Dérouler quelques tours et comparer au sens indiqué dans le dossier : impression à l'extérieur ou à l'intérieur, tête ou pied en premier.",
     ()),
    ("Impression : centrage, sens et couleur Pantone",
     "Comparer au BAT ou à l'échantillon validé : impression centrée dans la découpe, dans le bon sens, teinte conforme au nuancier Pantone, à la lumière du jour.",
     ()),
    ("Empreinte de découpe",
     "Décoller une étiquette : le contour doit se détacher net. Retourner la bande : le support ne doit pas être marqué ni coupé.",
     ("découpe",)),
    ("Pas entre étiquettes régulier",
     "Mesurer au réglet l'espace entre plusieurs étiquettes à la suite : il doit rester identique.",
     ()),
    ("Perforation",
     "Vérifier sa présence et sa position. La bande doit se détacher à la main sans se déchirer d'elle-même au déroulement.",
     ("perfo",)),
    ("Bobine finie : aspect général, serrage, découpe des bandes, fluage",
     "Flancs propres et plats, sans pli ni télescopage. Bobine ferme sous la pression de la main. Bords de bande nets et sans bavure. Aucune colle sortie sur les flancs.",
     ()),
)

AIDE_COLLE = "Peser plusieurs étiquettes d'une même bande, sur tous les fronts, et comparer les pesées entre elles."
AIDE_PAPIER = "Découper un échantillon au gabarit et le peser. Comparer à la valeur de la fiche technique."
AIDE_RELEASE = "Réaliser le test avec le test-release présent sur le poste."
AIDE_ENCRE = "Appliquer un ruban adhésif sur l'impression, bien appuyer, arracher d'un coup sec : aucune encre ne doit partir sur le ruban."
AIDE_TACK = "Poser l'étiquette sur la surface d'application prévue, appuyer, puis décoller."
AIDE_ECHANTILLON = "À chaque contrôle (début, milieu, fin), prélever une bande, noter la date, l'heure et le front, et la ranger dans le dossier de production."


def _choix(label, aide, reponses=("Conforme", "Non conforme"), visuel=False):
    it = {
        "id": nouvel_id(),
        "type": "choice",
        "label": label,
        "responses": list(reponses),
        "multi": False,
        "allow_other": False,
        "other_is_nc": False,
        "nc_responses": [reponses[1]],
        "comment_responses": [reponses[1]],
        "other_needs_comment": False,
        "required": True,
        "help": aide,
    }
    if visuel:
        it["visuel"] = True
    return it


def _norm(s):
    return " ".join(str(s or "").strip().lower().split())


def _prendre(items, test):
    """Retire et rend la première question existante qui passe `test`."""
    for i, it in enumerate(items):
        if test(it):
            return items.pop(i)
    return None


def appliquer(conn):
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    if "maintenance_alerts" not in tables:
        print(f"[MySifa] migration {NOM} : table absente, rien à faire.")
        return
    reprises = 0
    for r in conn.execute(
        """SELECT id, params FROM maintenance_alerts
           WHERE LOWER(nom) LIKE '%inspection%produits%finis%'"""
    ).fetchall():
        try:
            params = json.loads(r[1] or "{}")
        except (TypeError, ValueError):
            continue
        if not isinstance(params, dict):
            continue
        trig = params.get("trigger") or {}
        if trig.get("type") != "periodic":
            continue
        cl = params.setdefault("checklist", {})
        restants = [it for it in (cl.get("items") or []) if isinstance(it, dict)]
        if any(it.get("visuel") for it in restants):
            continue

        est_choix = lambda it: (it.get("type") or "choice") != "value"
        nouveaux = []
        for label, aide, anciens in VISUELS:
            noms = {_norm(label)} | {_norm(a) for a in anciens}
            it = _prendre(restants, lambda q: est_choix(q) and _norm(q.get("label")) in noms)
            if it is None:
                it = _choix(label, aide, visuel=True)
            else:
                it["visuel"] = True
                it.setdefault("help", aide)
            nouveaux.append(it)

        def _colle(q):
            return (q.get("type") == "value"
                    and (q.get("calcul_colle") or "colle" in _norm(q.get("label"))
                         or (q.get("points_libres") and _norm(q.get("unit")) == "g")))
        colle = _prendre(restants, _colle) or {
            "id": nouvel_id(), "type": "value", "label": "Grammage de colle", "unit": "g",
            "points_libres": True, "libelle_point": "Front", "min_points": 2, "max_points": 14,
            "required": True, "help": AIDE_COLLE}
        colle.setdefault("help", AIDE_COLLE)
        papier = _prendre(restants, lambda q: q.get("type") == "value" and "papier" in _norm(q.get("label"))) or {
            "id": nouvel_id(), "type": "value", "label": "Grammage papier", "unit": "g",
            "help": AIDE_PAPIER}
        release = _prendre(restants, lambda q: _norm(q.get("label")).startswith("release")) or {
            "id": nouvel_id(), "type": "value", "label": "Release", "help": AIDE_RELEASE}
        release.setdefault("help", AIDE_RELEASE)
        encre = _prendre(restants, lambda q: est_choix(q) and "encre" in _norm(q.get("label"))) or _choix("Tenue d'encre", AIDE_ENCRE)
        tack = _prendre(restants, lambda q: est_choix(q) and _norm(q.get("label")) == "tack") or _choix("Tack", AIDE_TACK)
        echantillon = _prendre(restants, lambda q: "chantillon" in _norm(q.get("label"))) or _choix(
            "Échantillon rangé dans le dossier de production", AIDE_ECHANTILLON, ("Fait", "Non fait"))
        nouveaux += [colle, papier, release, encre, tack, echantillon]
        # Questions existantes que la fiche ne cite pas : gardées, en fin de liste.
        nouveaux += restants

        cl["items"] = nouveaux
        cl["enabled"] = True
        trig["interval_minutes"] = INTERVALLE_MINUTES
        params["trigger"] = trig
        params["placement"] = "panneau"
        if not (params.get("description") or "").strip():
            params["description"] = DESCRIPTION
        conn.execute("UPDATE maintenance_alerts SET params = ? WHERE id = ?",
                     (json.dumps(params, ensure_ascii=False), r[0]))
        reprises += 1
    conn.commit()
    print(f"[MySifa] migration {NOM} : {reprises} contrôle(s) passé(s) en panneau.")
