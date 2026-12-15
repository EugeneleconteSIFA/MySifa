"""Notes produit — une note rédigée à partir d'un document importé.

Demande d'Eugène (15/12/2026) : « ajouter une note directement en important mon
document, et qu'une note de 2/3 phrases maximum se génère ». Cas d'origine :
l'email d'une réclamation client (problème d'enroulement, photos jointes) à
garder sur la référence produit pour la prochaine production.

Ce module LIT et PROPOSE, il n'écrit jamais en base. Le formulaire de note
reçoit le texte, le type et la case « Signaler au planning » ; l'utilisateur
relit, corrige et enregistre lui-même. Le document et les photos qu'il contient
partent en pièces jointes de la note : la note résume, les pièces prouvent.

La lecture des fichiers (email .eml/.msg avec ses pièces, PDF, photos, Word,
texte) est celle de la lecture de plainte NC (`qualite_nc_ia._lire_un`) : un
seul endroit sait ouvrir un email.
"""
from __future__ import annotations

import email
import email.policy
import json
import logging
import os
import re
from typing import Callable, Optional

from app.services import ia_usage
from app.services import qualite_nc_ia as lecture
from app.services.produit_memoire import LABELS_TYPE_SAVOIR, TYPES_SAVOIR
from config import SAVOIR_NOTE_IA_MODELE

log = logging.getLogger("mysifa.savoir_note_ia")

MAX_CARACTERES = 40_000
PHRASES_MAX = 3
TEXTE_MAX = 600
PHOTOS_MAX = 7          # + le document lui-même = 8 pièces, le maximum d'une note
PHOTO_OCTETS_MAX = 10 * 1024 * 1024


class NoteDocumentErreur(Exception):
    """Erreur à afficher telle quelle à l'utilisateur."""


# ─── Photos d'un email, à joindre à la note ───────────────────────

def photos_email(nom: str, data: bytes) -> list[tuple[str, bytes, str]]:
    """Images jointes à un email (.eml), dans l'ordre.

    `iter_attachments` ne rend pas les images intégrées au corps (logos de
    signature, référencés par cid dans le HTML) : seules les pièces jointes
    du message restent — dans l'email d'origine, les quatre photos du défaut.
    """
    if not str(nom or "").lower().endswith(".eml"):
        return []
    try:
        msg = email.message_from_bytes(data, policy=email.policy.default)
    except Exception:
        return []
    out: list[tuple[str, bytes, str]] = []
    for pj in msg.iter_attachments():
        mime = (pj.get_content_type() or "").lower()
        if not mime.startswith("image/"):
            continue
        try:
            contenu = pj.get_payload(decode=True) or b""
        except Exception:
            continue
        if not contenu or len(contenu) > PHOTO_OCTETS_MAX:
            continue
        out.append((pj.get_filename() or f"photo{len(out) + 1}.jpg", contenu, mime))
        if len(out) >= PHOTOS_MAX:
            break
    return out


# ─── Appel au modèle ───────────────────────────────────────────────

_OUTIL = {
    "name": "rediger_note",
    "description": "Enregistre la note produit rédigée à partir du document.",
    "input_schema": {
        "type": "object",
        "properties": {
            "texte": {"type": "string", "description":
                "La note, en français, 2 ou 3 phrases au plus : ce qui s'est passé (défaut, "
                "quantité, date, client si utile), puis ce qu'il faut faire ou vérifier à la "
                "prochaine production de ce produit."},
            "type": {"type": "string", "enum": list(TYPES_SAVOIR), "description":
                "Nature de la note : " + ", ".join(f"{k} = {v}" for k, v in LABELS_TYPE_SAVOIR.items())},
            "alerte_planning": {"type": "boolean", "description":
                "Vrai si la personne qui planifie la prochaine production doit en être avertie "
                "(réclamation, défaut à éviter, consigne à respecter)."},
            "a_verifier": {"type": "array", "items": {"type": "string"}, "description":
                "Points douteux que l'utilisateur doit vérifier (ex. produit cité différent de "
                "la référence de la note). Liste vide si tout est net."},
        },
        "required": ["texte", "type", "alerte_planning", "a_verifier"],
    },
}

_CONSIGNE = """Tu rédiges une note de la « mémoire produit » de SIFA, fabricant d'étiquettes adhésives. La note est rattachée à une référence produit et sera relue la prochaine fois que ce produit passe en fabrication : par le planificateur, le conducteur de la machine, l'ADV.

On te donne un document (souvent l'email d'une réclamation client, parfois un PDF, une photo, un compte-rendu).

Règles :
1. 2 ou 3 phrases AU PLUS, en français, factuelles. Pas de formule de politesse, pas de titre, pas de liste.
2. D'abord le fait : quoi, combien, quand, chez quel client si c'est utile. Puis ce qu'il faut faire ou vérifier à la prochaine production. Si le document ne dit pas quoi faire, dis ce qu'il faut contrôler, sans inventer de cause.
3. NE DEVINE RIEN : ni cause, ni réglage, ni quantité absente du document. Ce qui est incertain va dans a_verifier.
4. Pas de jugement sur la responsabilité de SIFA, pas de nom de personne de SIFA.
5. Type : « reclamation » pour une plainte client, « defaut » pour un défaut constaté en interne, « reglage », « matiere », « outillage », « controle » selon le sujet, « autre » sinon.
6. alerte_planning vrai pour une réclamation ou un défaut à éviter à la prochaine production.

Appelle obligatoirement l'outil `rediger_note`, une seule fois. Aucun texte en dehors de l'outil."""


def _limiter(texte: str) -> str:
    """Garde au plus PHRASES_MAX phrases : la consigne le demande, ceci le garantit."""
    t = re.sub(r"\s+", " ", str(texte or "")).strip()
    # Fin de phrase = ponctuation suivie d'une majuscule : « 3.5 mm » ou
    # « 14.12.2026 » ne coupent pas.
    phrases = [p.strip() for p in re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-ÖØ-Þ])", t) if p.strip()]
    t = " ".join(phrases[:PHRASES_MAX]) if phrases else t
    return t[:TEXTE_MAX].strip()


def _nettoyer(entree: dict) -> dict:
    texte = _limiter(entree.get("texte") or "")
    if not texte:
        raise NoteDocumentErreur("La lecture IA n'a pas rédigé de note — écrivez-la à la main.")
    t = entree.get("type")
    av = entree.get("a_verifier") or []
    return {
        "texte": texte,
        "type": t if t in TYPES_SAVOIR else "autre",
        "alerte_planning": bool(entree.get("alerte_planning")),
        "a_verifier": [str(x).strip()[:300] for x in av if str(x).strip()][:5] if isinstance(av, list) else [],
    }


def _entree_depuis(reponse) -> Optional[dict]:
    for bloc in reponse.content:
        if getattr(bloc, "type", "") == "tool_use":
            entree = bloc.input
            if isinstance(entree, str):
                try:
                    entree = json.loads(entree)
                except ValueError:
                    return None
            return entree if isinstance(entree, dict) else None
    texte = "".join(getattr(b, "text", "") or "" for b in reponse.content)
    m = re.search(r"\{.*\}", texte, re.S)
    if m:
        try:
            entree = json.loads(m.group(0))
            return entree if isinstance(entree, dict) else None
        except ValueError:
            return None
    return None


def proposer(ref_produit: str, nom: str, data: bytes, mime: str = "",
             appelant: Optional[Callable[[list], dict]] = None) -> dict:
    """Lit le document et rend `{texte, type, type_label, alerte_planning,
    a_verifier, notes, photos, modele}`. `photos` : (nom, octets, mime) des
    images jointes à un email. `appelant` remplace le modèle dans les tests."""
    if not data:
        raise NoteDocumentErreur("Fichier vide.")
    textes: list[str] = []
    binaires: list = []
    notes: list[str] = []
    jeton = lecture._DEJA.set(set())
    try:
        lecture._lire_un(nom or "document", data, mime or "", textes, binaires, notes)
    finally:
        lecture._DEJA.reset(jeton)
    if not textes and not binaires:
        raise NoteDocumentErreur("Rien de lisible dans ce document — "
                                 + (" ".join(notes) if notes else "importez un email, un PDF, une photo ou un document Word."))
    texte = "\n\n".join(textes)
    if len(texte) > MAX_CARACTERES:
        texte = texte[:MAX_CARACTERES]
        notes.append("Document très long : seul le début a été lu.")
    blocs: list[dict] = []
    for nom_b, b in binaires:
        blocs.append({"type": "text", "text": f"Pièce : {nom_b}"})
        blocs.append(b)
    blocs.append({"type": "text", "text":
                  f"Référence produit de la note : {ref_produit}\n\n"
                  + (texte or "(pas de texte, seulement les pièces ci-dessus)")})

    if appelant is not None:
        entree = appelant(blocs)
        modele = "test"
    else:
        client = lecture._client_anthropic()
        if client is None:
            raise NoteDocumentErreur("Lecture IA indisponible : clé ANTHROPIC_API_KEY absente sur le serveur.")
        modele = SAVOIR_NOTE_IA_MODELE
        try:
            reponse = client.messages.create(
                # max_tokens large : la réflexion des modèles 5.5 y compte.
                model=modele, max_tokens=4000, system=_CONSIGNE,
                tools=[_OUTIL],
                # Les modèles 5.x refusent tool_choice « tool » / « any » : la consigne exige l'appel.
                tool_choice={"type": "auto"},
                messages=[{"role": "user", "content": blocs}],
            )
        except Exception as e:
            detail = getattr(e, "message", None) or str(e)
            log.warning("Note produit depuis un document en échec (%s) : %s", type(e).__name__, detail[:500])
            code = getattr(e, "status_code", None)
            raise NoteDocumentErreur(
                f"Lecture IA en échec ({type(e).__name__}{' ' + str(code) if code else ''}) — écrivez la note à la main.")
        try:
            ia_usage.noter(reponse, "note_produit")
            ia_usage.preciser(modele_demande=modele, fichiers=1)
        except Exception:
            pass
        entree = _entree_depuis(reponse)
    if not isinstance(entree, dict):
        raise NoteDocumentErreur("La lecture IA n'a rien rendu — réessayez ou écrivez la note à la main.")
    res = _nettoyer(entree)
    res["type_label"] = LABELS_TYPE_SAVOIR.get(res["type"], "Autre")
    res["notes"] = notes
    res["photos"] = photos_email(nom, data)
    res["modele"] = modele
    return res
