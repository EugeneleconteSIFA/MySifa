"""
Clients équivalents : deux noms pour un même donneur d'ordre.

Le planning porte le nom livré (« OKAIDI », « PROSOL »), le devis celui du
groupe (« IDKIDS », « Grand Frais »). Aucun mot commun : le rapprochement
perdait vingt points et se taisait. Personne ne tient de table à la main : les
équivalences s'apprennent des dossiers, à deux niveaux de confiance.

- « decide » : quelqu'un a rattaché ces deux noms sur au moins deux commandes.
  L'équivalence vaut un nom identique ; avec le prix exact de la commande, une
  validation automatique est permise.
- « prix » : au moins deux commandes ont le format, la laize et le prix d'un
  devis à cet autre nom. Une coïncidence reste possible : elle aide à PROPOSER
  le bon devis, elle ne valide jamais rien.

Les propositions et validations du moteur n'enseignent rien : il apprendrait de
ses propres erreurs. Une seule commande ne suffit jamais.
"""

from __future__ import annotations

from bisect import bisect_left

COMMANDES_MINIMUM = 2


def _commande(entree: dict) -> str:
    """Ce qui distingue deux commandes : dix lignes de la même n'en font qu'une."""
    from app.services.devis_prix_commande import marches
    from app.services.rentabilite_reel import racines_commande

    ref, num = entree.get("reference"), entree.get("numero_of")
    r = racines_commande({"numero_of": num, "reference": ref}, [])
    m = marches(num, ref)
    return r[0] if r else ("marché " + m[0] if m else str(ref or entree.get("id") or "").strip())


def preuves(devis_rows: list[dict], entrees: list[dict], decides: dict[int, int],
            rejets: dict[int, set] | None = None) -> list[dict]:
    """Chaque fois qu'un nom du planning et un nom de devis se répondent.

    `decides` : {planning_entry_id: devis_id} des liaisons décidées PAR QUELQU'UN.
    `entrees` : lignes du planning, avec leur `prix_vendu`."""
    from app.services import devis_rapprochement as rap

    par_id = {int(d["id"]): d for d in devis_rows}
    rejets = rejets or {}
    prix = sorted((p, int(d["id"])) for d in devis_rows for p in (d.get("prix_mille") or []))
    noms = {i: rap.normaliser_client(d.get("client")) for i, d in par_id.items()}
    out = []

    def noter(entree, devis_id, source):
        ce, cd = rap.normaliser_client(entree.get("client")), noms.get(devis_id)
        if ce and cd and not rap.meme_client(cd, ce):
            out.append({"planning": ce, "devis": cd, "commande": _commande(entree),
                        "entree": int(entree["id"]), "source": source})

    for e in entrees:
        eid = int(e["id"])
        if decides.get(eid):
            noter(e, int(decides[eid]), "decide")
        vendu = e.get("prix_vendu") or {}
        if not vendu.get("fort"):
            continue
        vus = set()
        for v in vendu["prix"]:
            tol = rap.tolerance_prix(vendu, v)
            i = bisect_left(prix, (v - tol, 0))
            while i < len(prix) and prix[i][0] <= v + tol:
                did = prix[i][1]
                i += 1
                if did in vus or did in rejets.get(eid, ()):
                    continue
                vus.add(did)
                if rap.meme_format(par_id[did], e) and rap.meme_laize(par_id[did], e):
                    noter(e, did, "prix")
    return out


def equivalents(entree: dict, liste: list[dict]) -> dict[str, str]:
    """{nom de devis: « decide » ou « prix »} pour le client de ce dossier.

    La décision prise sur le dossier lui-même ne compte pas : elle se
    confirmerait toute seule."""
    from app.services import devis_rapprochement as rap

    ce = rap.normaliser_client(entree.get("client"))
    if not ce:
        return {}
    eid = int(entree.get("id") or 0)
    commandes: dict[tuple, set] = {}
    for p in liste:
        if p["source"] == "decide" and p["entree"] == eid:
            continue
        if rap.meme_client(p["planning"], ce):
            commandes.setdefault((p["devis"], p["source"]), set()).add(p["commande"])
    out: dict[str, str] = {}
    for (nom, source), cmd in commandes.items():
        if len(cmd) >= COMMANDES_MINIMUM and out.get(nom) != "decide":
            out[nom] = source
    return out
