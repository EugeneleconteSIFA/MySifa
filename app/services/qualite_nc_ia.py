"""MyQualité — lecture d'une plainte client pour préremplir une nouvelle NC.

On dépose ce que le client a envoyé : l'email (.eml, .msg), un PDF, des
photos, un document Word, ou le texte de l'email collé. Le modèle lit le tout
et propose les champs de la NC : client, référence produit, n° de commande,
date, quantité, observation, origine et gravité.

Ce module ne fait que LIRE et proposer : il n'écrit jamais en base. La fenêtre
« Nouvelle NC » remplit ses champs avec la proposition, l'utilisateur relit et
crée la NC lui-même. Un champ que la plainte ne donne pas reste vide : le
modèle a pour consigne de ne rien deviner.

Formats lus :
- .eml : en-têtes (de, date, objet), corps texte ou HTML, et les pièces jointes
  de l'email (PDF, images, texte) lues comme des fichiers déposés ;
- .msg (Outlook) : lu par `outlook_msg` (en-tête et corps) ;
- PDF : couche texte, ou le PDF tel quel s'il est numérisé ;
- images : envoyées telles quelles ;
- .docx, .txt, .csv, .html : texte.
"""
from __future__ import annotations

import base64
import email
import email.policy
import html as html_module
import io
import json
import logging
import os
import re
from typing import Optional

from app.services import ia_usage
from config import NC_IA_MODELE

MAX_FICHIERS = 12
MAX_CARACTERES = 60_000          # texte total envoyé au modèle
MAX_BLOCS_BINAIRES = 12          # images et PDF numérisés
MAX_OCTETS_BINAIRE = 8 * 1024 * 1024

log = logging.getLogger("mysifa.qualite_nc_ia")

TYPES_NC = ("client", "interne", "fournisseur", "logistique")
GRAVITES = ("mineure", "majeure", "critique")


from contextvars import ContextVar

_DEJA: ContextVar[Optional[set]] = ContextVar("nc_plainte_deja", default=None)


class LecturePlainteErreur(Exception):
    """Erreur à afficher telle quelle à l'utilisateur."""


# ─── Lecture des fichiers ──────────────────────────────────────────

def _ext(nom: str) -> str:
    return nom.lower().rsplit(".", 1)[-1] if "." in (nom or "") else ""


def _texte_html(h: str) -> str:
    h = re.sub(r"(?is)<(script|style|head)[^>]*>.*?</\1>", " ", h or "")
    h = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</li>", "\n", h)
    h = re.sub(r"<[^>]+>", " ", h)
    h = html_module.unescape(h)
    h = re.sub(r"[ \t\xa0]+", " ", h)
    return re.sub(r"\n\s*\n+", "\n\n", h).strip()


def _texte_pdf(data: bytes) -> str:
    try:
        import pdfplumber
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            pages = [(p.extract_text() or "").strip() for p in pdf.pages[:30]]
        return "\n\n".join(f"### Page {i}\n{t}" for i, t in enumerate(pages, 1) if t)
    except Exception:
        return ""


def _images_docx(data: bytes) -> list:
    """Photos collées dans un Word (rapport de réclamation, constat)."""
    import zipfile
    out = []
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for i in z.infolist():
                if i.filename.startswith("word/media/") and _ext(i.filename) in _MIME_IMAGES:
                    out.append((i.filename.rsplit("/", 1)[-1], z.read(i)))
    except Exception:
        pass
    return out


def _texte_docx(data: bytes) -> str:
    try:
        import docx
        d = docx.Document(io.BytesIO(data))
        lignes = [p.text for p in d.paragraphs if p.text.strip()]
        for t in d.tables:
            for r in t.rows:
                lignes.append(" | ".join(c.text.strip() for c in r.cells))
        return "\n".join(lignes)
    except Exception:
        return ""


def _texte_msg(data: bytes) -> str:
    """Email Outlook en texte : en-tête puis corps. Lu par `outlook_msg`, sans
    dépendance. L'ancien repli (chaînes UTF-16 prises au hasard dans le
    fichier) sortait les noms des flux internes : il est retiré, un .msg
    illisible rend "" et l'appelant le dit."""
    import email
    import email.policy
    from app.services.outlook_msg import msg_vers_eml

    brut = msg_vers_eml(data)
    if not brut:
        return ""
    msg = email.message_from_bytes(brut, policy=email.policy.default)
    corps = ""
    for genre in ("plain", "html"):
        partie = msg.get_body(preferencelist=(genre,))
        if partie is None:
            continue
        try:
            t = partie.get_content()
        except Exception:
            continue
        t = _texte_html(t) if genre == "html" else t
        if len(t.strip()) > len(corps.strip()):
            corps = t
    return (f"De : {msg.get('From', '')}\nDate : {msg.get('Date', '')}\n"
            f"Objet : {msg.get('Subject', '')}\n\n{corps}").strip()


IMAGE_MAX_OCTETS = 3_500_000    # le modèle refuse une image de plus de 5 Mo une fois encodée
IMAGE_MAX_PX = 1600


def _mime_reel(data: bytes) -> Optional[str]:
    """Type d'une image d'après son contenu : l'extension ment souvent (photo .jpg en PNG, HEIC…)."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _image_acceptable(data: bytes) -> tuple[Optional[bytes], Optional[str]]:
    """Rend (contenu, type) prêts pour le modèle, réduits si besoin ; (None, None) si illisible."""
    mime = _mime_reel(data)
    if mime and len(data) <= IMAGE_MAX_OCTETS:
        return data, mime
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(data))
        im.thumbnail((IMAGE_MAX_PX, IMAGE_MAX_PX))
        if im.mode not in ("RGB", "L"):
            im = im.convert("RGB")
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=82)
        return buf.getvalue(), "image/jpeg"
    except Exception:
        return None, None


def _bloc_binaire(nom: str, data: bytes, mime: str) -> Optional[dict]:
    if mime == "application/pdf":
        if len(data) > MAX_OCTETS_BINAIRE:
            return None
        b64 = base64.standard_b64encode(data).decode()
        return {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": b64}}
    data, mime = _image_acceptable(data)
    if not data:
        return None
    b64 = base64.standard_b64encode(data).decode()
    return {"type": "image", "source": {"type": "base64", "media_type": mime, "data": b64}}


_MIME_IMAGES = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "gif": "image/gif", "webp": "image/webp"}


def _lire_un(nom: str, data: bytes, mime: str, textes: list, binaires: list, notes: list,
             profondeur: int = 0, deja: Optional[set] = None) -> None:
    import hashlib
    deja = _DEJA.get() if deja is None else deja
    if deja is not None:
        empreinte = hashlib.sha1(data).hexdigest()
        if empreinte in deja:
            return
        deja.add(empreinte)
    ext = _ext(nom)
    mime = (mime or "").lower()
    if ext == "eml" or mime == "message/rfc822":
        try:
            msg = email.message_from_bytes(data, policy=email.policy.default)
        except Exception:
            notes.append(f"{nom} : email illisible.")
            return
        # Texte brut et HTML : on garde le plus complet (certains clients mail
        # n'envoient qu'un texte brut tronqué à côté du HTML).
        texte = ""
        for genre in ("plain", "html"):
            corps = msg.get_body(preferencelist=(genre,))
            if corps is None:
                continue
            try:
                t = corps.get_content()
            except Exception:
                continue
            if genre == "html":
                t = _texte_html(t)
            if len(t.strip()) > len(texte.strip()):
                texte = t
        textes.append(f"=== Email {nom}\nDe : {msg.get('From', '')}\nÀ : {msg.get('To', '')}\n"
                      f"Date : {msg.get('Date', '')}\nObjet : {msg.get('Subject', '')}\n\n{texte}")
        if profondeur < 2:
            for pj in msg.iter_attachments():
                try:
                    contenu = pj.get_content()
                except Exception:
                    continue
                if isinstance(contenu, str):
                    contenu = contenu.encode("utf-8", "ignore")
                if isinstance(contenu, email.message.Message):
                    contenu = contenu.as_bytes()
                _lire_un(pj.get_filename() or "piece_jointe", contenu, pj.get_content_type(),
                         textes, binaires, notes, profondeur + 1)
        return
    if ext == "msg":
        t = _texte_msg(data)
        if t:
            textes.append(f"=== Email Outlook {nom}\n{t}")
        else:
            notes.append(f"{nom} : email Outlook illisible — enregistrez-le en .eml ou collez son texte.")
        return
    if ext == "pdf" or mime == "application/pdf":
        t = _texte_pdf(data)
        if t:
            textes.append(f"=== PDF {nom}\n{t}")
        elif len(binaires) < MAX_BLOCS_BINAIRES and (b := _bloc_binaire(nom, data, "application/pdf")):
            binaires.append((nom, b))
        else:
            notes.append(f"{nom} : PDF numérisé trop lourd, non lu.")
        return
    if ext in _MIME_IMAGES or mime in _MIME_IMAGES.values():
        m = _MIME_IMAGES.get(ext) or mime
        if len(binaires) < MAX_BLOCS_BINAIRES and (b := _bloc_binaire(nom, data, m)):
            binaires.append((nom, b))
        else:
            notes.append(f"{nom} : image non lue (trop lourde ou trop nombreuses).")
        return
    if ext == "docx":
        t = _texte_docx(data)
        images = _images_docx(data)
        if t:
            textes.append(f"=== Document {nom}\n{t}")
        for nom_img, contenu in images:
            _lire_un(f"{nom} › {nom_img}", contenu, "", textes, binaires, notes, profondeur + 1)
        if not t and not images:
            notes.append(f"{nom} : document illisible.")
        return
    if ext in ("txt", "csv", "htm", "html") or mime.startswith("text/"):
        t = data.decode("utf-8", "ignore")
        if ext in ("htm", "html") or mime == "text/html":
            t = _texte_html(t)
        textes.append(f"=== Texte {nom}\n{t}")
        return
    notes.append(f"{nom} : format non lu par l'IA (gardé en pièce jointe).")


# ─── Appel au modèle ───────────────────────────────────────────────

_OUTIL = {
    "name": "remplir_nc",
    "description": "Enregistre les champs de la non-conformité lus dans la plainte du client.",
    "input_schema": {
        "type": "object",
        "properties": {
            "client": {"type": "string", "description": "Vide si absent. Société qui se plaint (raison sociale), pas la personne."},
            "contact": {"type": "string", "description": "Vide si absent. Personne qui écrit, avec son email si présent : « Prénom Nom <email> »."},
            "ref_produit": {"type": "string", "description": "Vide si absent. Référence produit / article SIFA ou du client concernée."},
            "numero_commande": {"type": "string", "description": "Vide si absent. N° de commande, d'AR ou de BL cité."},
            "date_nc": {"type": "string", "description": "Vide si absent. Date de la réclamation, AAAA-MM-JJ."},
            "quantite_concernee": {"type": "string", "description": "Vide si absent. Quantité touchée telle qu'écrite (« 150 000 ex », « 12 rouleaux »)."},
            "observation": {"type": "string", "description": "Ce que le client constate, en français, factuel, 2 à 6 phrases : défaut, où, combien, conséquence chez lui, ce qu'il demande."},
            "type_nc": {"type": "string", "enum": list(TYPES_NC)},
            "gravite": {"type": "string", "enum": list(GRAVITES)},
            "a_verifier": {"type": "array", "items": {"type": "string"},
                           "description": "Points douteux ou contradictoires que l'utilisateur doit vérifier."},
        },
        "required": ["observation", "type_nc", "gravite", "a_verifier"],
    },
}

_CONSIGNE = """Tu lis une plainte reçue par SIFA, fabricant d'étiquettes adhésives, pour ouvrir une non-conformité (NC).

Règles :
1. NE DEVINE RIEN. Un champ absent de la plainte vaut null. Pas de référence, de quantité ou de date inventée.
2. Le CLIENT est la société qui se plaint, jamais SIFA ni ses salariés. Dans un fil d'emails, l'expéditeur externe le plus ancien est en général le client. Si la liste des clients connus contient cette société, reprends son orthographe exacte.
3. La DATE est celle de la réclamation du client (premier email du client), au format AAAA-MM-JJ.
4. OBSERVATION : en français même si la plainte est dans une autre langue ; factuelle, sans formule de politesse, sans jugement sur la responsabilité de SIFA.
5. ORIGINE (type_nc) : « client » pour une réclamation client ; « fournisseur » si c'est SIFA qui se plaint d'une matière reçue ; « logistique » si le problème est le transport ou la livraison (casse, retard, erreur de quantité livrée) ; « interne » sinon.
6. GRAVITÉ : « critique » si sécurité, rappel produit, ligne du client arrêtée ou risque réglementaire ; « majeure » si lot inutilisable, retour ou refabrication demandée ; « mineure » sinon. Dans le doute entre deux, prends la plus forte et dis-le dans a_verifier.
7. a_verifier : liste courte de ce que l'utilisateur doit contrôler (référence lue sur une photo floue, deux numéros de commande différents, etc.). Liste vide si tout est net.

Appelle obligatoirement l'outil `remplir_nc`, une seule fois. Aucun texte en dehors de l'outil."""


def _client_anthropic():
    cle = os.getenv("ANTHROPIC_API_KEY", "")
    if not cle:
        return None
    try:
        import anthropic
    except Exception:
        return None
    return anthropic.Anthropic(api_key=cle)


def _nettoyer(entree: dict) -> dict:
    out: dict = {}
    for k in ("client", "contact", "ref_produit", "numero_commande", "quantite_concernee", "observation"):
        v = entree.get(k)
        out[k] = str(v).strip()[:4000] if v not in (None, "") else None
    d = str(entree.get("date_nc") or "").strip()
    out["date_nc"] = d if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) else None
    out["type_nc"] = entree.get("type_nc") if entree.get("type_nc") in TYPES_NC else "client"
    out["gravite"] = entree.get("gravite") if entree.get("gravite") in GRAVITES else "mineure"
    av = entree.get("a_verifier") or []
    out["a_verifier"] = [str(x).strip()[:300] for x in av if str(x).strip()][:8] if isinstance(av, list) else []
    return out


def analyser(fichiers: list[tuple[str, bytes, str]], texte_colle: str = "",
             clients_connus: Optional[list[str]] = None, appelant=None) -> dict:
    """Lit la plainte et rend `{champs, notes, modele}`.

    `fichiers` : liste de (nom, contenu, type MIME). `appelant` remplace l'appel
    au modèle dans les tests : il reçoit les blocs et rend l'entrée de l'outil.
    """
    if len(fichiers) > MAX_FICHIERS:
        raise LecturePlainteErreur(f"Trop de fichiers — {MAX_FICHIERS} au plus.")
    textes: list[str] = []
    binaires: list = []
    notes: list[str] = []
    if (texte_colle or "").strip():
        textes.append("=== Texte collé par l'utilisateur\n" + texte_colle.strip())
    jeton = _DEJA.set(set())
    try:
        for nom, data, mime in fichiers:
            _lire_un(nom or "fichier", data or b"", mime or "", textes, binaires, notes)
    finally:
        _DEJA.reset(jeton)
    if not textes and not binaires:
        raise LecturePlainteErreur("Rien de lisible dans ce qui a été déposé — "
                                   + (" ".join(notes) if notes else "déposez l'email, un PDF ou collez le texte."))

    texte = "\n\n".join(textes)
    if len(texte) > MAX_CARACTERES:
        texte = texte[:MAX_CARACTERES]
        notes.append("Plainte très longue : seul le début a été lu.")
    contexte = ""
    if clients_connus:
        contexte = "\n\nClients connus (orthographe à reprendre si c'est l'un d'eux) :\n" + "\n".join(clients_connus[:300])
    blocs: list[dict] = []
    for nom, b in binaires:
        blocs.append({"type": "text", "text": f"Pièce : {nom}"})
        blocs.append(b)
    blocs.append({"type": "text", "text": (texte or "(pas de texte, seulement les pièces ci-dessus)") + contexte})

    if appelant is not None:
        entree = appelant(blocs)
        modele = "test"
    else:
        client = _client_anthropic()
        if client is None:
            raise LecturePlainteErreur("Lecture IA indisponible : clé ANTHROPIC_API_KEY absente sur le serveur.")
        modele = NC_IA_MODELE
        try:
            reponse = client.messages.create(
                model=modele, max_tokens=2000, system=_CONSIGNE,
                tools=[_OUTIL],
                # Outil non imposé : les modèles récents refusent tool_choice « tool » / « any ».
                # La consigne exige l'appel ; à défaut, le JSON rendu en texte est relu.
                tool_choice={"type": "auto"},
                messages=[{"role": "user", "content": blocs}],
            )
        except Exception as e:
            detail = getattr(e, "message", None) or str(e)
            log.warning("Lecture de plainte NC en échec (%s) : %s", type(e).__name__, detail[:500])
            raise LecturePlainteErreur(f"Lecture IA en échec — {type(e).__name__} : {detail[:300]}")
        ia_usage.noter(reponse, "nc_plainte")
        ia_usage.preciser(modele_demande=modele, fichiers=len(fichiers))
        entree = None
        for bloc in reponse.content:
            if getattr(bloc, "type", "") == "tool_use":
                entree = bloc.input
                if isinstance(entree, str):
                    try:
                        entree = json.loads(entree)
                    except ValueError:
                        entree = None
                break
        if entree is None:
            texte_rendu = "".join(getattr(b, "text", "") for b in reponse.content)
            m = re.search(r"\{.*\}", texte_rendu, re.S)
            if m:
                try:
                    entree = json.loads(m.group(0))
                except ValueError:
                    entree = None
    if not isinstance(entree, dict):
        raise LecturePlainteErreur("La lecture IA n'a rien rendu — réessayez ou remplissez la NC à la main.")
    return {"champs": _nettoyer(entree), "notes": notes, "modele": modele}
