"""
MyAO › Prospects — recherche IA d'une société et email de premier contact.

Recherche : Claude cherche la société sur le web (`web_search`), lit son site
(`web_fetch`), puis rend une fiche par l'outil `proposer_fiche`. La fiche
n'est qu'un BROUILLON : elle porte ses sources, un niveau de confiance et la
liste de ce qui reste incertain, et un humain la valide avant tout
enregistrement. Les homonymies sont fréquentes (même nom, autre pays, autre
métier) : le modèle doit les signaler plutôt que de fusionner deux entités.

Email : un modèle rédigé dans la langue du prospect, rendu en texte. MySifa
n'envoie rien : la page ouvre la messagerie de l'utilisateur par `mailto:`.

La clé vit dans `.env` (ANTHROPIC_API_KEY) et n'est jamais loguée. Chaque
appel passe par `ia_usage.noter` pour le suivi de consommation.
"""
from __future__ import annotations

import json
import os
from typing import Any, Optional

from config import (
    APP_ORG_NAME,
    PROSPECTS_ACTIVITE_SOCIETE,
    PROSPECTS_IA_LECTURES_MAX,
    PROSPECTS_IA_MODELE,
    PROSPECTS_IA_RECHERCHES_MAX,
    PROSPECT_LANGUES,
    PROSPECT_OBJECTIFS_EMAIL,
)
from app.services import ia_usage

MAX_TOKENS = 16000
MAX_TOURS = 6   # reprises après `pause_turn` (recherche serveur trop longue)


class ErreurProspectIA(Exception):
    """Message factuel, affiché tel quel."""


def _client():
    cle = os.getenv("ANTHROPIC_API_KEY", "")
    if not cle:
        return None
    import anthropic
    return anthropic.Anthropic(api_key=cle)


def _options() -> dict:
    # Repli serveur en cas de refus du classifieur (même mécanisme que l'agent).
    return {
        "extra_headers": {"anthropic-beta": "server-side-fallback-2026-07-01"},
        "extra_body": {"output_config": {"effort": "medium"}, "fallbacks": "default"},
    }


# ── Fiche ───────────────────────────────────────────────────────────────

def _schema_fiche(domaines: list[str]) -> dict:
    liste = {"type": "array", "items": {"type": "string"}}
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["nom", "pays", "code_pays", "ville", "domaine_code", "activite",
                     "confiance", "incertitudes", "sources"],
        "properties": {
            "nom": {"type": "string", "description": "Raison sociale de l'entité retenue."},
            "groupe": {"type": "string", "description": "Groupe auquel elle appartient, vide sinon."},
            "entites_liees": {**liste, "description": "Autres entités du même groupe ou homonymes repérés."},
            "pays": {"type": "string", "description": "Pays, en français (ex. Chine, Inde, Turquie)."},
            "code_pays": {"type": "string", "description": "Code ISO 3166-1 alpha-2, en majuscules."},
            "ville": {"type": "string"},
            "adresse": {"type": "string"},
            "lat": {"type": "number", "description": "Latitude de la ville ou du site."},
            "lon": {"type": "number", "description": "Longitude de la ville ou du site."},
            "site_web": {"type": "string"},
            "domaine_code": {"type": "string", "enum": domaines},
            "activite": {"type": "string", "description": "Résumé de l'activité en 1 à 3 phrases, en français."},
            "catalogue": {**liste, "description": "Produits ou gammes pertinents."},
            "certifications": {**liste, "description": "ISO, FSC, etc. — uniquement si une source le dit."},
            "salons": liste,
            "emails": liste,
            "telephones": liste,
            "linkedin": liste,
            "personnes": {
                "type": "array",
                "items": {
                    "type": "object", "additionalProperties": False,
                    "required": ["nom"],
                    "properties": {"nom": {"type": "string"}, "fonction": {"type": "string"},
                                   "email": {"type": "string"}},
                },
            },
            "pertinence_sifa": {"type": "string", "description": "En quoi cette société peut fournir l'entreprise, en français."},
            "confiance": {"type": "string", "enum": ["haute", "moyenne", "basse"]},
            "incertitudes": {"type": "string", "description": "Ce qui n'est pas vérifié, homonymies, contradictions."},
            "langue": {"type": "string", "enum": [c for c, _ in PROSPECT_LANGUES],
                       "description": "Langue conseillée pour un premier email."},
            "sources": {
                "type": "array",
                "items": {
                    "type": "object", "additionalProperties": False,
                    "required": ["url"],
                    "properties": {"url": {"type": "string"}, "titre": {"type": "string"}},
                },
            },
        },
    }


def _consigne(domaines: list[dict]) -> str:
    lignes = "\n".join(f"- {d['code']} : {d['libelle']}" for d in domaines)
    return (
        f"Tu prépares une fiche de prospection fournisseur pour {APP_ORG_NAME}, "
        f"{PROSPECTS_ACTIVITE_SOCIETE}.\n\n"
        "Méthode :\n"
        "1. Cherche la société sur le web, puis lis son site officiel (page d'accueil, à propos, "
        "produits, contact) avec web_fetch.\n"
        "2. Les homonymes sont fréquents (même nom dans un autre pays ou un autre métier). Si "
        "l'indice fourni (ville, pays, produit) désigne une entité précise, retiens celle-là. "
        "Cite les autres dans entites_liees et explique le doute dans incertitudes.\n"
        "3. N'invente rien : un email, un téléphone, une certification ou une adresse n'entre dans "
        "la fiche que si une source le donne. Champ inconnu = vide.\n"
        "4. confiance : haute si le site officiel confirme l'entité et son activité ; moyenne si "
        "les sources sont indirectes ; basse si l'entité elle-même est douteuse.\n"
        "5. lat/lon : coordonnées approximatives de la ville du site retenu.\n\n"
        f"Domaines possibles (domaine_code) :\n{lignes}\n\n"
        "Termine TOUJOURS en appelant l'outil proposer_fiche, une seule fois, avec la fiche "
        "complète. Rédige les textes en français."
    )


def _extraire_texte(contenu) -> str:
    return "".join(getattr(b, "text", "") for b in contenu if getattr(b, "type", "") == "text")


def _sources_citees(contenu) -> list[dict]:
    """URLs réellement lues pendant la recherche — complètent les sources de la fiche."""
    vues: list[dict] = []
    for b in contenu:
        t = getattr(b, "type", "")
        if t == "web_search_tool_result":
            res = getattr(b, "content", None)
            if isinstance(res, list):
                for r in res[:8]:
                    url = getattr(r, "url", "")
                    if url:
                        vues.append({"url": url, "titre": getattr(r, "title", "") or ""})
        elif t == "web_fetch_tool_result":
            res = getattr(b, "content", None)
            url = getattr(res, "url", "") if res is not None else ""
            if url:
                vues.append({"url": url, "titre": "Page lue"})
    return vues


def normaliser_fiche(brute: dict, domaines: list[str]) -> dict:
    """Nettoie une fiche (IA ou saisie) : types, bornes, listes, contacts regroupés."""
    def txt(k, n=2000):
        v = brute.get(k)
        return str(v).strip()[:n] if v not in (None, "") else ""

    def lst(v, n=40):
        if isinstance(v, str):
            v = [x.strip() for x in v.replace("\n", ",").split(",")]
        if not isinstance(v, list):
            return []
        return [str(x).strip()[:300] for x in v if str(x).strip()][:n]

    def num(k, lo, hi):
        try:
            f = float(brute.get(k))
        except (TypeError, ValueError):
            return None
        return f if lo <= f <= hi else None

    contacts = brute.get("contacts") if isinstance(brute.get("contacts"), dict) else {}
    personnes = brute.get("personnes", contacts.get("personnes", []))
    if not isinstance(personnes, list):
        personnes = []
    sources = brute.get("sources") or []
    if not isinstance(sources, list):
        sources = []
    propres_sources = []
    for s in sources[:30]:
        if isinstance(s, str):
            s = {"url": s}
        if isinstance(s, dict) and str(s.get("url") or "").startswith(("http://", "https://")):
            propres_sources.append({"url": str(s["url"])[:500], "titre": str(s.get("titre") or "")[:200]})
    dom = txt("domaine_code", 60)
    conf = txt("confiance", 20)
    langue = txt("langue", 5) or "en"
    site = txt("site_web", 300)
    if site and not site.startswith(("http://", "https://")):
        site = "https://" + site
    return {
        "nom": txt("nom", 200),
        "groupe": txt("groupe", 200),
        "entites_liees": lst(brute.get("entites_liees")),
        "pays": txt("pays", 80),
        "code_pays": txt("code_pays", 2).upper(),
        "ville": txt("ville", 120),
        "adresse": txt("adresse", 400),
        "lat": num("lat", -90, 90),
        "lon": num("lon", -180, 180),
        "site_web": site,
        "domaine_code": dom if dom in domaines else (domaines[0] if domaines else ""),
        "activite": txt("activite"),
        "catalogue": lst(brute.get("catalogue")),
        "certifications": lst(brute.get("certifications")),
        "salons": lst(brute.get("salons")),
        "contacts": {
            "emails": lst(brute.get("emails", contacts.get("emails"))),
            "telephones": lst(brute.get("telephones", contacts.get("telephones"))),
            "linkedin": lst(brute.get("linkedin", contacts.get("linkedin"))),
            "personnes": [
                {"nom": str(p.get("nom") or "")[:120], "fonction": str(p.get("fonction") or "")[:120],
                 "email": str(p.get("email") or "")[:200]}
                for p in personnes[:20] if isinstance(p, dict) and p.get("nom")
            ],
        },
        "pertinence_sifa": txt("pertinence_sifa"),
        "confiance": conf if conf in ("haute", "moyenne", "basse") else "moyenne",
        "incertitudes": txt("incertitudes"),
        "langue": langue if langue in {c for c, _ in PROSPECT_LANGUES} else "en",
        "sources": propres_sources,
    }


def _outils_fiche(codes: list[str], recherches: int, lectures: int) -> list[dict]:
    outils: list[dict] = []
    if recherches:
        outils.append({"type": "web_search_20260209", "name": "web_search", "max_uses": recherches})
    if lectures:
        outils.append({"type": "web_fetch_20260209", "name": "web_fetch", "max_uses": lectures})
    outils.append({
        "name": "proposer_fiche",
        "description": "Rend la fiche prospect complète. À appeler une seule fois, en dernier.",
        "strict": True,
        "input_schema": _schema_fiche(codes),
    })
    return outils


def _obtenir_fiche(client, systeme: str, messages: list[dict], outils: list[dict], codes: list[str]) -> dict:
    """Boucle commune : reprend après `pause_turn`, rend la fiche passée à proposer_fiche."""
    vues: list[dict] = []
    ia_usage.preciser(modele_demande=PROSPECTS_IA_MODELE)
    for _ in range(MAX_TOURS):
        try:
            rep = client.messages.create(
                model=PROSPECTS_IA_MODELE, max_tokens=MAX_TOKENS,
                system=systeme, tools=outils, messages=messages, **_options())
        except Exception as e:
            raise ErreurProspectIA(f"Appel au modèle en échec : {type(e).__name__}.")
        ia_usage.noter(rep, "prospects")
        vues += _sources_citees(rep.content)
        if rep.stop_reason == "refusal":
            raise ErreurProspectIA("Le modèle a refusé la demande.")
        fiche = next((b.input for b in rep.content
                      if getattr(b, "type", "") == "tool_use" and b.name == "proposer_fiche"), None)
        if isinstance(fiche, dict):
            propre = normaliser_fiche(fiche, codes)
            deja = {s["url"] for s in propre["sources"]}
            for s in vues:
                if s["url"] not in deja and len(propre["sources"]) < 15:
                    propre["sources"].append(s)
                    deja.add(s["url"])
            return propre
        messages.append({"role": "assistant", "content": rep.content})
        if rep.stop_reason == "pause_turn":
            continue
        # Fin sans fiche : on relance en le demandant explicitement.
        messages.append({"role": "user", "content": "Appelle maintenant proposer_fiche avec la fiche complète."})
    raise ErreurProspectIA("Aucune fiche proposée par le modèle. Préciser la société (ville, pays) et relancer.")


def rechercher_societe(requete: str, domaines: list[dict], indice: str = "", completer: Optional[list[str]] = None) -> dict:
    """Recherche web + lecture du site, rend une fiche normalisée.

    `completer` : champs à chercher en priorité (complément d'une fiche
    existante : catalogue, contacts, certifications, sources).
    Lève ErreurProspectIA avec un message lisible en cas d'échec.
    """
    client = _client()
    if client is None:
        raise ErreurProspectIA("Recherche IA indisponible — clé ANTHROPIC_API_KEY absente du serveur.")
    codes = [d["code"] for d in domaines] or ["autre"]
    demande = f"Société à rechercher : {requete.strip()[:200]}"
    if indice.strip():
        demande += f"\nIndice (plaquette, salon, ville…) : {indice.strip()[:500]}"
    if completer:
        demande += ("\nLa fiche existe déjà : concentre-toi sur ce qui lui manque — " + ", ".join(completer[:6]) +
                    ". Catalogue = gammes et produits précis ; contacts = emails et téléphones commerciaux publiés.")
    return _obtenir_fiche(client, _consigne(domaines), [{"role": "user", "content": demande}],
                          _outils_fiche(codes, PROSPECTS_IA_RECHERCHES_MAX, PROSPECTS_IA_LECTURES_MAX), codes)


# Types de fichiers acceptés à l'import (plaquette, carte de visite, catalogue).
TYPES_IMPORT = {
    "image/jpeg": "image", "image/png": "image", "image/webp": "image", "image/gif": "image",
    "application/pdf": "document",
}


def lire_document(octets: bytes, mime: str, domaines: list[dict], nom_fichier: str = "") -> dict:
    """Plaquette, carte de visite ou catalogue (photo ou PDF) → fiche brouillon.

    Claude lit le document (vision), puis vérifie l'entité sur le web : une
    plaquette de salon cite souvent un groupe et plusieurs usines, le site
    officiel dit laquelle est la bonne.
    """
    client = _client()
    if client is None:
        raise ErreurProspectIA("Lecture IA indisponible — clé ANTHROPIC_API_KEY absente du serveur.")
    genre = TYPES_IMPORT.get(mime)
    if not genre:
        raise ErreurProspectIA("Format non lu : photo (JPEG, PNG, WebP) ou PDF.")
    import base64
    donnees = base64.standard_b64encode(octets).decode("ascii")
    bloc = ({"type": "image", "source": {"type": "base64", "media_type": mime, "data": donnees}} if genre == "image"
            else {"type": "document", "source": {"type": "base64", "media_type": mime, "data": donnees}})
    codes = [d["code"] for d in domaines] or ["autre"]
    consigne = (
        "Ce document est une plaquette, une carte de visite ou un catalogue de fournisseur, rapporté d'un salon"
        + (f" (fichier « {nom_fichier[:80]} »)" if nom_fichier else "") + ". "
        "Relève tout ce qu'il dit : raison sociale, groupe, adresse, site, emails, téléphones, personnes et "
        "fonctions, produits, certifications, salons. Si plusieurs sites ou usines sont cités, retiens le siège "
        "ou l'usine principale et cite les autres dans entites_liees. Vérifie ensuite l'entité sur le web "
        "(site officiel) et complète la fiche. Ce qui vient du document seul, non confirmé, va dans incertitudes."
    )
    messages = [{"role": "user", "content": [bloc, {"type": "text", "text": consigne}]}]
    ia_usage.preciser(fichiers=1)
    return _obtenir_fiche(client, _consigne(domaines), messages, _outils_fiche(codes, 3, 3), codes)


# ── Email de premier contact ────────────────────────────────────────────

def _libelle_langue(code: str) -> str:
    return dict(PROSPECT_LANGUES).get(code, "Anglais")


def rediger_email(prospect: dict, expediteur: dict, langue: str, consigne: str = "", objectif: str = "") -> dict:
    """Rend {objet, corps} dans la langue demandée. Repli sur un modèle fixe sans clé.

    `objectif` : code de PROSPECT_OBJECTIFS_EMAIL (présentation, échantillon,
    tarif, fiche technique) ; le texte cite le catalogue du prospect.
    """
    client = _client()
    nom_exp = (expediteur.get("nom") or "").strip()
    if client is None:
        return modele_email_fixe(prospect, nom_exp, langue)
    fiche = {k: prospect.get(k) for k in ("nom", "pays", "ville", "activite", "catalogue", "certifications", "pertinence_sifa")}
    but = next((c for code, _, c in PROSPECT_OBJECTIFS_EMAIL if code == objectif), PROSPECT_OBJECTIFS_EMAIL[0][2])
    personne = next((x for x in (prospect.get("contacts") or {}).get("personnes") or [] if x.get("nom")), None)
    texte = (
        f"Rédige un email de premier contact, en {_libelle_langue(langue)}, de la part de "
        f"{nom_exp or 'un acheteur'} ({APP_ORG_NAME}, {PROSPECTS_ACTIVITE_SOCIETE}) à la société "
        f"ci-dessous, rencontrée en salon ou repérée en prospection. But : {but}. Cite nommément un "
        "ou deux produits de son catalogue qui nous intéressent (s'il est connu). Ton professionnel et "
        "direct, 100 à 160 mots, sans formule commerciale creuse, sans emoji. Signe avec le nom de "
        f"l'expéditeur et {APP_ORG_NAME}.\n\n"
        + (f"Destinataire connu : {personne.get('nom')}" + (f", {personne.get('fonction')}" if personne.get('fonction') else "") + ".\n" if personne else "")
        + f"Société : {json.dumps(fiche, ensure_ascii=False)}"
    )
    if consigne.strip():
        texte += f"\n\nPrécision de l'acheteur : {consigne.strip()[:500]}"
    outil = {
        "name": "rendre_email",
        "description": "Rend l'objet et le corps de l'email.",
        "strict": True,
        "input_schema": {
            "type": "object", "additionalProperties": False, "required": ["objet", "corps"],
            "properties": {"objet": {"type": "string"}, "corps": {"type": "string"}},
        },
    }
    ia_usage.preciser(modele_demande=PROSPECTS_IA_MODELE)
    try:
        rep = client.messages.create(
            model=PROSPECTS_IA_MODELE, max_tokens=4000, tools=[outil],
            messages=[{"role": "user", "content": texte + "\n\nRends l'email avec l'outil rendre_email."}],
            **_options())
    except Exception as e:
        raise ErreurProspectIA(f"Appel au modèle en échec : {type(e).__name__}.")
    ia_usage.noter(rep, "prospects")
    sortie = next((b.input for b in rep.content
                   if getattr(b, "type", "") == "tool_use" and b.name == "rendre_email"), None)
    if not isinstance(sortie, dict) or not sortie.get("corps"):
        brut = _extraire_texte(rep.content).strip()
        if not brut:
            return modele_email_fixe(prospect, nom_exp, langue)
        return {"objet": f"{APP_ORG_NAME} — {prospect.get('nom') or ''}".strip(), "corps": brut, "ia": True}
    return {"objet": str(sortie["objet"])[:200], "corps": str(sortie["corps"])[:6000], "ia": True}


_MODELES_FIXES = {
    "fr": ("Prise de contact — {org}",
           "Bonjour,\n\nJe suis {exp}, chez {org}, {act}.\n\nVotre offre ({nom}) nous intéresse. "
           "Pourriez-vous nous transmettre votre catalogue, les fiches techniques des produits "
           "concernés, vos minimums de commande et vos conditions de livraison en France ?\n\n"
           "Cordialement,\n{exp}\n{org}"),
    "en": ("Introduction — {org}",
           "Hello,\n\nMy name is {exp}, from {org}.\n\n"
           "We are interested in your products ({nom}). Could you send us your catalogue, the "
           "technical data sheets, your minimum order quantities and your delivery terms to France?\n\n"
           "Best regards,\n{exp}\n{org}"),
}


def modele_email_fixe(prospect: dict, nom_exp: str, langue: str) -> dict:
    objet, corps = _MODELES_FIXES["fr" if langue == "fr" else "en"]
    vals = {"org": APP_ORG_NAME, "exp": nom_exp or APP_ORG_NAME, "nom": prospect.get("nom") or "",
            "act": PROSPECTS_ACTIVITE_SOCIETE.split(";")[0]}
    return {"objet": objet.format(**vals), "corps": corps.format(**vals), "ia": False}
