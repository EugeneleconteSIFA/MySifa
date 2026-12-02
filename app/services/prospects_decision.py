"""
MyAO › Prospects — l'IA au service de la décision.

- `interpreter(texte, ref)` : une phrase (« complexeurs thermiques en Inde
  certifiés FSC ») devient des filtres de la page. Sans clé, un repli local
  reconnaît domaines, pays, confiance et mots-clés.
- `decouvrir(texte, domaines)` : quand la base n'a rien, Claude cherche de
  nouvelles sociétés sur le web et rend une liste courte ; chacune peut
  ensuite être ajoutée par la recherche habituelle (brouillon validé).
- `profil_achats(conn)` : ce que l'entreprise achète réellement — familles et
  désignations des matières de MyStock, fournisseurs actifs du carnet.
- `scorer(prospects, profil)` : score de pertinence 0–100 et sa justification.
- `comparer(prospects, question, profil)` : synthèse d'une comparaison.

Toute consommation passe par ia_usage (fonction « prospects »).
"""
from __future__ import annotations

import json
import re
import unicodedata
from typing import Optional

from config import APP_ORG_NAME, PROSPECTS_ACTIVITE_SOCIETE, PROSPECTS_IA_MODELE, PROSPECTS_IA_RECHERCHES_MAX
from app.services import ia_usage
from app.services.prospects_ia import ErreurProspectIA, _client, _options

LIMITE_PROFIL = 4000   # caractères du profil d'achat envoyés au modèle


def _norm(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", (s or "").lower()) if not unicodedata.combining(c))


def _appel(client, *, systeme: str, contenu, outil: dict, effort: str = "low", outils_web: Optional[list] = None,
           max_tokens: int = 8000) -> dict:
    """Un appel qui rend l'entrée de l'outil `outil` (reprise après pause_turn)."""
    opts = _options()
    opts["extra_body"] = {**opts["extra_body"], "output_config": {"effort": effort}}
    messages: list = [{"role": "user", "content": contenu}]
    outils = (outils_web or []) + [outil]
    ia_usage.preciser(modele_demande=PROSPECTS_IA_MODELE)
    for _ in range(6):
        try:
            rep = client.messages.create(model=PROSPECTS_IA_MODELE, max_tokens=max_tokens, system=systeme,
                                         tools=outils, messages=messages, **opts)
        except Exception as e:
            raise ErreurProspectIA(f"Appel au modèle en échec : {type(e).__name__}.")
        ia_usage.noter(rep, "prospects")
        if rep.stop_reason == "refusal":
            raise ErreurProspectIA("Le modèle a refusé la demande.")
        sortie = next((b.input for b in rep.content if getattr(b, "type", "") == "tool_use" and b.name == outil["name"]), None)
        if isinstance(sortie, dict):
            return sortie
        messages.append({"role": "assistant", "content": rep.content})
        if rep.stop_reason != "pause_turn":
            messages.append({"role": "user", "content": f"Réponds maintenant avec l'outil {outil['name']}."})
    raise ErreurProspectIA("Pas de réponse exploitable du modèle.")


# ── Recherche en langage naturel ───────────────────────────────────────

def interpreter_local(texte: str, ref: dict) -> dict:
    """Repli sans IA : reconnaissance par mots des référentiels."""
    t = _norm(texte)
    out = {"domaines": [], "pays": [], "confiance": [], "statut": [], "mots": [], "societe": "", "source": "local"}
    reste = t
    for d in ref.get("domaines", []):
        lib = _norm(d["libelle"])
        racine = lib.split()[0][:6]
        if lib in t or (len(racine) >= 5 and racine in t):
            out["domaines"].append(d["code"])
            reste = reste.replace(lib, " ")
            # « complexeurs » a servi au domaine : il ne devient pas un mot-clé.
            reste = re.sub(r"\b" + re.escape(racine) + r"[a-z]*", " ", reste)
    for p in ref.get("pays", []):
        n = _norm(p)
        if n and re.search(r"\b" + re.escape(n) + r"\b", t):
            out["pays"].append(p)
            reste = reste.replace(n, " ")
    for c in ref.get("confiances", []):
        if _norm(c["libelle"]) in t:
            out["confiance"].append(c["code"])
    vides = {"en", "de", "des", "du", "la", "le", "les", "et", "ou", "a", "au", "aux", "pour", "avec", "qui", "sont", "certifie",
             "certifies", "certifiee", "certifiees", "fournisseur", "fournisseurs", "societe", "societes", "prospect", "prospects"}
    for m in re.findall(r"[a-z0-9]+", reste):
        if m not in vides and len(m) > 2:
            out["mots"].append(m)
    out["mots"] = out["mots"][:6]
    return out


def interpreter(texte: str, ref: dict) -> dict:
    client = _client()
    if client is None:
        return interpreter_local(texte, ref)
    outil = {
        "name": "appliquer_filtres",
        "description": "Filtres de la liste des prospects qui traduisent la demande.",
        "strict": True,
        "input_schema": {
            "type": "object", "additionalProperties": False,
            "required": ["domaines", "pays", "confiance", "statut", "mots", "societe"],
            "properties": {
                "domaines": {"type": "array", "items": {"type": "string", "enum": [d["code"] for d in ref["domaines"]] or ["_"]}},
                "pays": {"type": "array", "items": {"type": "string"},
                         "description": "Pays tels qu'écrits dans la liste fournie (en français)."},
                "confiance": {"type": "array", "items": {"type": "string", "enum": [c["code"] for c in ref["confiances"]]}},
                "statut": {"type": "array", "items": {"type": "string", "enum": [s["code"] for s in ref["statuts"]] or ["_"]}},
                "mots": {"type": "array", "items": {"type": "string"},
                         "description": "Mots-clés à chercher dans les fiches (produit, matière, certification), courts, en français ou en anglais tels qu'écrits dans les catalogues. Tous doivent figurer dans la fiche : n'en mettre que les indispensables."},
                "societe": {"type": "string", "description": "Nom d'une société précise si la demande en désigne une, sinon vide."},
            },
        },
    }
    systeme = ("Tu traduis une demande d'acheteur en filtres pour une liste de prospects fournisseurs. "
               "Domaines : " + json.dumps(ref["domaines"], ensure_ascii=False) + ". Pays présents : " +
               json.dumps(ref["pays"], ensure_ascii=False) + ". Étapes : " + json.dumps(ref["statuts"], ensure_ascii=False) +
               ". « certifié FSC » donne le mot-clé FSC. Une région (Asie, Europe) donne la liste des pays présents qui en font partie.")
    try:
        f = _appel(client, systeme=systeme, contenu=texte[:500], outil=outil, effort="low", max_tokens=2000)
    except ErreurProspectIA:
        return interpreter_local(texte, ref)
    pays_ok = set(ref.get("pays", []))
    return {
        "domaines": [x for x in f.get("domaines", []) if any(d["code"] == x for d in ref["domaines"])],
        "pays": [x for x in f.get("pays", []) if x in pays_ok],
        "confiance": [x for x in f.get("confiance", []) if x in {c["code"] for c in ref["confiances"]}],
        "statut": [x for x in f.get("statut", []) if x in {s["code"] for s in ref["statuts"]}],
        "mots": [str(m)[:40] for m in f.get("mots", [])][:6],
        "societe": str(f.get("societe") or "")[:120],
        "source": "ia",
    }


def decouvrir(texte: str, domaines: list[dict]) -> list[dict]:
    """Nouvelles sociétés trouvées sur le web pour une demande : [{nom, pays, ville, site_web, resume}]."""
    client = _client()
    if client is None:
        raise ErreurProspectIA("Recherche IA indisponible — clé ANTHROPIC_API_KEY absente du serveur.")
    outil = {
        "name": "proposer_societes",
        "description": "Liste des sociétés trouvées, les plus pertinentes d'abord (8 au plus).",
        "strict": True,
        "input_schema": {
            "type": "object", "additionalProperties": False, "required": ["societes"],
            "properties": {"societes": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["nom", "pays", "resume"],
                "properties": {"nom": {"type": "string"}, "pays": {"type": "string", "description": "En français."},
                               "ville": {"type": "string"}, "site_web": {"type": "string"},
                               "resume": {"type": "string", "description": "Une phrase en français : ce qu'elle fabrique ou vend."}}}}},
        },
    }
    systeme = (f"Tu cherches des fournisseurs pour {APP_ORG_NAME}, {PROSPECTS_ACTIVITE_SOCIETE}. "
               "Ne propose que des fabricants ou négociants réels, avec leur site officiel quand tu l'as vu. "
               "Domaines suivis : " + ", ".join(d["libelle"] for d in domaines) + ".")
    web = [{"type": "web_search_20260209", "name": "web_search", "max_uses": PROSPECTS_IA_RECHERCHES_MAX}]
    r = _appel(client, systeme=systeme, contenu="Trouve des sociétés qui correspondent à : " + texte[:400],
               outil=outil, effort="medium", outils_web=web)
    out = []
    for s in (r.get("societes") or [])[:8]:
        site = str(s.get("site_web") or "")[:300]
        if site and not site.startswith(("http://", "https://")):
            site = "https://" + site
        out.append({"nom": str(s.get("nom") or "")[:200], "pays": str(s.get("pays") or "")[:80],
                    "ville": str(s.get("ville") or "")[:120], "site_web": site, "resume": str(s.get("resume") or "")[:400]})
    return [s for s in out if s["nom"]]


# ── Profil d'achat, score, comparaison ─────────────────────────────────

def profil_achats(conn) -> str:
    """Texte court : familles de matières achetées et fournisseurs actifs."""
    lignes: list[str] = []
    try:
        rows = conn.execute(
            "SELECT COALESCE(NULLIF(categorie,''),'autre') AS cat, COUNT(*) AS n, "
            "GROUP_CONCAT(designation, ' | ') AS ex FROM (SELECT categorie, designation FROM matieres_premieres "
            "WHERE COALESCE(actif,1)=1 ORDER BY id DESC) GROUP BY cat ORDER BY n DESC LIMIT 15").fetchall()
        for r in rows:
            ex = " | ".join((r["ex"] or "").split(" | ")[:6])
            lignes.append(f"- Matières « {r['cat']} » ({r['n']}) : {ex}")
    except Exception:
        pass
    try:
        rows = conn.execute(
            "SELECT nom, categories, pays FROM fournisseurs_fsc WHERE COALESCE(actif,1)=1 "
            "AND fusionne_dans IS NULL ORDER BY nom LIMIT 120").fetchall()
        f = [f"{r['nom']}" + (f" [{', '.join(json.loads(r['categories']) if r['categories'] else [])}]" if r["categories"] else "")
             + (f" ({r['pays']})" if r["pays"] else "") for r in rows]
        if f:
            lignes.append("Fournisseurs actuels : " + " ; ".join(f))
    except Exception:
        pass
    texte = "\n".join(lignes) or "Aucune donnée d'achat en base."
    return texte[:LIMITE_PROFIL]


def _resume_prospect(p: dict) -> dict:
    c = p.get("contacts") or {}
    return {"id": p.get("id"), "nom": p.get("nom"), "groupe": p.get("groupe"), "pays": p.get("pays"), "ville": p.get("ville"),
            "domaine": p.get("domaine_code"), "activite": (p.get("activite") or "")[:400],
            "catalogue": (p.get("catalogue") or [])[:15], "certifications": (p.get("certifications") or [])[:8],
            "confiance": p.get("confiance"), "contacts_connus": bool(c.get("emails") or c.get("telephones") or c.get("personnes"))}


def scorer(prospects: list[dict], profil: str) -> list[dict]:
    """[{id, score, justification}] pour des prospects (10 à 15 par appel)."""
    client = _client()
    if client is None:
        raise ErreurProspectIA("Score IA indisponible — clé ANTHROPIC_API_KEY absente du serveur.")
    ids = [p["id"] for p in prospects]
    outil = {
        "name": "rendre_scores",
        "description": "Un score par prospect fourni.",
        "strict": True,
        "input_schema": {
            "type": "object", "additionalProperties": False, "required": ["scores"],
            "properties": {"scores": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["id", "score", "justification"],
                "properties": {"id": {"type": "integer"}, "score": {"type": "integer"},
                               "justification": {"type": "string", "description": "Deux phrases au plus, en français, factuelles."}}}}},
        },
    }
    systeme = (
        f"Tu évalues des prospects fournisseurs pour {APP_ORG_NAME}, {PROSPECTS_ACTIVITE_SOCIETE}.\n"
        "Ce que l'entreprise achète réellement :\n" + profil + "\n\n"
        "Score de 0 à 100 : 80+ = fournit directement des matières achetées aujourd'hui, avec une offre crédible "
        "(certifications, catalogue précis) ; 50–79 = pertinent mais à confirmer ; 20–49 = indirect (machines, "
        "services, négoce lointain) ; moins de 20 = hors sujet. Une fiche de confiance basse perd des points. "
        "Un fournisseur déjà au carnet n'est pas un prospect : le signaler dans la justification."
    )
    r = _appel(client, systeme=systeme, contenu=json.dumps([_resume_prospect(p) for p in prospects], ensure_ascii=False),
               outil=outil, effort="low")
    out = []
    for s in r.get("scores") or []:
        try:
            i, sc = int(s.get("id")), int(s.get("score"))
        except (TypeError, ValueError):
            continue
        if i in ids:
            out.append({"id": i, "score": max(0, min(100, sc)), "justification": str(s.get("justification") or "")[:600]})
    return out


def comparer(prospects: list[dict], question: str, profil: str) -> str:
    client = _client()
    if client is None:
        raise ErreurProspectIA("Synthèse IA indisponible — clé ANTHROPIC_API_KEY absente du serveur.")
    outil = {
        "name": "rendre_synthese",
        "description": "Synthèse de la comparaison.",
        "strict": True,
        "input_schema": {"type": "object", "additionalProperties": False, "required": ["synthese"],
                         "properties": {"synthese": {"type": "string", "description": "En français, 120 à 200 mots, sans titre ni emoji."}}},
    }
    systeme = (f"Tu conseilles l'acheteur de {APP_ORG_NAME}, {PROSPECTS_ACTIVITE_SOCIETE}.\n"
               "Ce que l'entreprise achète :\n" + profil + "\n\nCompare les prospects fournis et réponds à la question. "
               "Dis lequel retenir et pourquoi, ce qui reste à vérifier, et cite les éléments des fiches. Si les fiches "
               "ne permettent pas de trancher, dis-le.")
    q = question.strip()[:400] or "Lequel retenir, et pourquoi ?"
    r = _appel(client, systeme=systeme, outil=outil, effort="medium",
               contenu="Question : " + q + "\n\nProspects : " + json.dumps([_resume_prospect(p) for p in prospects], ensure_ascii=False))
    return str(r.get("synthese") or "")[:4000]
