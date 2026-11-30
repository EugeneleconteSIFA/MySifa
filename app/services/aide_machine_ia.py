"""Aide machine — diagnostic assisté par l'IA.

Le conducteur décrit un problème (et peut joindre une photo de l'écran
d'alarme ou du défaut). Claude répond à partir de la documentation de la
machine — fiches et documents de la GED — et du contexte atelier (dernières
saisies, dossier en cours).

Règles tenues par la consigne et contrôlées ici :
- la réponse cite ses sources (identifiants F<n> pour une fiche, D<n> pour un
  document) ; un identifiant inconnu est retiré avant d'être affiché ;
- quand la documentation ne couvre pas le cas, la réponse le dit (`couvert`)
  et renvoie vers le chef d'atelier ou la maintenance au lieu d'inventer ;
- jamais de contournement d'une sécurité, intervention machine arrêtée.

La documentation part dans un bloc système mis en cache : deux questions de
suite sur la même machine ne repaient pas sa lecture complète.
"""
from __future__ import annotations

import base64
import json
import os
from typing import Optional

from app.services import aide_machine as am
from app.services import ia_usage
from config import (AIDE_MACHINE_CORPUS_MAX_CAR, AIDE_MACHINE_DOC_MAX_CAR,
                    AIDE_MACHINE_IA_MODELE, APP_ORG_NAME, aide_machine_themes)

_MAX_TOKENS = 8000
_MORCEAU = 3000
IMAGES = {"image/png", "image/jpeg", "image/gif", "image/webp"}


class AideMachineErreur(Exception):
    """Message affichable tel quel."""


def _client():
    cle = os.getenv("ANTHROPIC_API_KEY", "")
    if not cle:
        return None
    try:
        import anthropic
    except Exception:
        return None
    return anthropic.Anthropic(api_key=cle)


_SCHEMA = {
    "type": "object",
    "properties": {
        "resume": {"type": "string"},
        "securite": {"type": "string"},
        "etapes": {"type": "array", "items": {
            "type": "object",
            "properties": {"texte": {"type": "string"},
                           "sources": {"type": "array", "items": {"type": "string"}}},
            "required": ["texte", "sources"], "additionalProperties": False}},
        "si_ca_ne_suffit_pas": {"type": "string"},
        "couvert": {"type": "string", "enum": ["oui", "partiel", "non"]},
        "a_lire": {"type": "array", "items": {"type": "string"}},
        "questions": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["resume", "securite", "etapes", "si_ca_ne_suffit_pas", "couvert", "a_lire", "questions"],
    "additionalProperties": False,
}


def _consigne(machine: str) -> str:
    return f"""Tu es l'assistant atelier de {APP_ORG_NAME}. Tu aides un conducteur ou un aide conducteur de la machine « {machine} » à comprendre et résoudre un problème technique, ou à retrouver une routine, un réglage, une procédure.

Ta seule référence est la documentation fournie ci-dessous : des fiches atelier (identifiant F<n>) et des documents machine (identifiant D<n>). Le contexte atelier (dernières saisies de production) et la photo éventuelle servent à comprendre la situation, pas de référence technique.

Règles :
- Sécurité d'abord. Jamais de contournement d'une sécurité, d'un capot, d'un arrêt d'urgence ou d'un interverrouillage. Toute intervention dans la machine se fait machine arrêtée. Si le problème touche l'électricité, l'hydraulique sous pression ou une sécurité, dis d'arrêter et d'appeler la maintenance. Mets dans `securite` ce qui doit être respecté avant d'agir (vide si rien de particulier).
- N'invente aucune valeur (température, tension, pression, vitesse, position, temps). Une valeur ne figure dans la réponse que si elle est dans la documentation, avec sa source.
- Un réglage à la fois, en commençant par le plus probable et le plus simple à vérifier. Dis quoi observer après chaque étape.
- Si une photo d'écran est jointe : lis le numéro et le texte de l'alarme, puis cherche-les dans la documentation.
- Si la documentation ne couvre pas le cas : `couvert` = "non", dis-le clairement dans `resume`, propose seulement des vérifications sans risque et oriente vers le chef d'atelier ou la maintenance dans `si_ca_ne_suffit_pas`. Couvert en partie : "partiel".
- S'il manque une information pour trancher (message exact, moment où le défaut apparaît, matière), pose au plus trois questions courtes dans `questions`.
- `etapes` : actions concrètes, dans l'ordre, une par entrée, chacune avec les identifiants des sources sur lesquelles elle s'appuie (F12, D3). Une étape sans source est permise seulement pour une vérification de bon sens, sans valeur chiffrée.
- `a_lire` : identifiants des fiches ou documents à ouvrir pour aller plus loin (trois au plus).
- Français simple, phrases courtes, vocabulaire de l'atelier. Pas de formule de politesse, pas d'emoji. Tutoiement exclu : phrases à l'infinitif (« Vérifier la tension turret »).
- Pour une question de formation (routine, procédure, réglage) plutôt qu'une panne : `resume` présente la routine, `etapes` la déroule."""


# ─── Corpus ─────────────────────────────────────────────────────────

def _score(texte_norm: str, toks: list[str]) -> int:
    return sum(texte_norm.count(t) for t in toks)


def _resserrer(texte: str, toks: list[str], budget: int) -> str:
    """Document trop long : garde les morceaux qui parlent de la question,
    dans l'ordre du document."""
    if len(texte) <= budget:
        return texte
    morceaux = [texte[i:i + _MORCEAU] for i in range(0, len(texte), _MORCEAU)]
    notes = sorted(range(len(morceaux)), key=lambda i: -_score(am.normaliser(morceaux[i]), toks))
    garde, total = set(), 0
    for i in notes:
        if total + len(morceaux[i]) > budget:
            break
        garde.add(i)
        total += len(morceaux[i])
    return "\n[…]\n".join(morceaux[i] for i in sorted(garde))


def corpus(conn, machine: str, question: str) -> tuple[str, dict]:
    """(texte du corpus, références {id: {type, id, titre}})."""
    libelles = {t["cle"]: t["libelle"] for t in aide_machine_themes()}
    refs: dict[str, dict] = {}
    parts = ["# Fiches atelier\n"]
    for f in am.fiches(conn, machine=machine, avec_contenu=True):
        rid = f"F{f['id']}"
        refs[rid] = {"type": "fiche", "id": f["id"], "titre": f["titre"]}
        portee = ", ".join(f["machines"]) if f["machines"] else "toutes machines"
        meta = " · ".join(x for x in (libelles.get(f["theme"], f["theme"]), f["equipement"], portee, f["source"]) if x)
        parts.append(f"<fiche id=\"{rid}\" titre=\"{f['titre']}\">\n({meta})\n{f['contenu']}\n</fiche>\n")
    texte = "\n".join(parts)

    arbo = am.arborescence(conn)
    docs = [d for d in am.documents(conn, arbo, machine=machine, avec_texte=True) if d["lisible_ia"]]
    toks = am.mots(question)
    budget = max(0, AIDE_MACHINE_CORPUS_MAX_CAR - len(texte))
    docs.sort(key=lambda d: -_score(am.normaliser(d["nom"] + " " + (d["contenu_txt"] or "")[:200000]), toks))
    blocs = []
    for d in docs:
        if budget < 2000:
            break
        contenu = _resserrer(d["contenu_txt"] or "", toks, min(AIDE_MACHINE_DOC_MAX_CAR, budget))
        rid = f"D{d['id']}"
        refs[rid] = {"type": "document", "id": d["id"], "titre": d["nom"]}
        portee = d["machine"] or "toutes machines"
        blocs.append(f"<document id=\"{rid}\" nom=\"{d['nom']}\" machine=\"{portee}\">\n{contenu}\n</document>\n")
        budget -= len(contenu)
    if blocs:
        texte += "\n# Documents machine\n\n" + "\n".join(blocs)
    return texte, refs


def _texte_contexte(ctx: dict) -> str:
    lignes = [f"Machine : {ctx['machine']}"]
    d = ctx.get("dossier")
    if d:
        lignes.append("Dossier en cours : " + " · ".join(x for x in (d.get("no_dossier"), d.get("client"), d.get("designation")) if x))
    if ctx.get("saisies"):
        lignes.append("Dernières saisies de production (24 h, la plus récente d'abord) :")
        for s in ctx["saisies"]:
            com = f" — « {s['commentaire']} »" if s.get("commentaire") else ""
            lignes.append(f"- {(s['date_operation'] or '').replace('T', ' ')[:16]} · {s['operation']}"
                          f"{' · ' + s['no_dossier'] if s.get('no_dossier') else ''}{com}")
    else:
        lignes.append("Aucune saisie de production sur cette machine depuis 24 h.")
    return "\n".join(lignes)


# ─── Appel ──────────────────────────────────────────────────────────

def demander(conn, *, machine: str, question: str, no_dossier: Optional[str] = None,
             historique: Optional[list[dict]] = None, photo: Optional[dict] = None) -> dict:
    """Rend {resume, securite, etapes[{texte, sources[{id,type,titre}]}], si_ca_ne_suffit_pas,
    couvert, a_lire[...], questions[...], modele}."""
    client = _client()
    if client is None:
        raise AideMachineErreur("Assistant indisponible — clé ANTHROPIC_API_KEY absente du serveur.")
    texte_corpus, refs = corpus(conn, machine, question + " " + " ".join(
        (h.get("question") or "") for h in (historique or [])))
    ctx = am.contexte(conn, machine, no_dossier)

    contenu = []
    if photo:
        contenu.append({"type": "image", "source": {"type": "base64", "media_type": photo["mime"],
                                                     "data": base64.standard_b64encode(photo["contenu"]).decode()}})
        contenu.append({"type": "text", "text": "Photo prise au poste par le conducteur (ci-dessus)."})
    echanges = ""
    for h in (historique or [])[-4:]:
        echanges += f"Question précédente : {h.get('question', '')}\nRéponse donnée : {h.get('resume', '')}\n\n"
    contenu.append({"type": "text", "text": (
        "Contexte atelier :\n" + _texte_contexte(ctx) + "\n\n"
        + (("Échange en cours :\n" + echanges) if echanges else "")
        + "Question du conducteur :\n" + question)})

    try:
        reponse = client.messages.create(
            model=AIDE_MACHINE_IA_MODELE,
            max_tokens=_MAX_TOKENS,
            system=[{"type": "text", "text": _consigne(machine)},
                    {"type": "text", "text": "Documentation de la machine :\n\n" + texte_corpus,
                     "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": contenu}],
            extra_headers={"anthropic-beta": "server-side-fallback-2026-07-01"},
            extra_body={"output_config": {"effort": "medium",
                                          "format": {"type": "json_schema", "schema": _SCHEMA}},
                        "fallbacks": "default"},
        )
    except Exception as e:
        raise AideMachineErreur(f"Appel à l'assistant en échec : {e}")
    ia_usage.noter(reponse, "aide_machine")
    ia_usage.preciser(modele_demande=AIDE_MACHINE_IA_MODELE, fichiers=1 if photo else 0)

    raison = getattr(reponse, "stop_reason", "")
    if raison == "refusal":
        raise AideMachineErreur("L'assistant a refusé cette demande. Reformuler la question.")
    if raison == "max_tokens":
        raise AideMachineErreur("Réponse tronquée — poser une question plus précise.")
    brut = "".join(getattr(b, "text", "") for b in reponse.content if getattr(b, "type", "") == "text").strip()
    try:
        r = json.loads(brut)
    except ValueError:
        raise AideMachineErreur("Réponse illisible de l'assistant — recommencer.")

    def _sources(ids) -> list[dict]:
        vus, out = set(), []
        for i in ids or []:
            i = str(i).strip().upper()
            if i in refs and i not in vus:
                vus.add(i)
                out.append({"ref": i, **refs[i]})
        return out

    return {
        "resume": str(r.get("resume") or "").strip(),
        "securite": str(r.get("securite") or "").strip(),
        "etapes": [{"texte": str(e.get("texte") or "").strip(), "sources": _sources(e.get("sources"))}
                   for e in (r.get("etapes") or []) if str(e.get("texte") or "").strip()][:15],
        "si_ca_ne_suffit_pas": str(r.get("si_ca_ne_suffit_pas") or "").strip(),
        "couvert": r.get("couvert") if r.get("couvert") in ("oui", "partiel", "non") else "partiel",
        "a_lire": _sources(r.get("a_lire"))[:3],
        "questions": [str(q).strip() for q in (r.get("questions") or []) if str(q).strip()][:3],
        "modele": getattr(reponse, "model", AIDE_MACHINE_IA_MODELE),
        "nb_documents": sum(1 for k in refs if k.startswith("D")),
    }
