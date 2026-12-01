"""
MyAO › Prospects — logo de chaque entreprise, récupéré et servi par MySifa.

Récupération (côté serveur, jamais depuis le navigateur ni par un service
tiers) : la page d'accueil du site du prospect est lue, puis les candidats
sont essayés dans cet ordre —
  1. une image « logo » de l'en-tête (img dont la classe, l'id, le alt ou le
     fichier contient « logo »), le vrai logo dans la plupart des sites ;
  2. apple-touch-icon (carré, lisible en petit) ;
  3. og:image, seulement si son adresse évoque un logo (sinon c'est souvent
     une photo d'usine ou un bandeau) ;
  4. les icônes déclarées, puis /favicon.ico en dernier recours.
Le premier qui passe les contrôles est gardé dans data/uploads/prospects_logos/.

Contrôles :
- mêmes garde-fous réseau que l'icône (prospects_icones) : http/https, port
  par défaut, hôte public uniquement, redirections vérifiées ;
- 4 s et 512 Ko pour la page, 4 s et 1 Mo par image ;
- images reconnues aux premiers octets ; avec Pillow, décodées puis réduites
  à 256 px au plus et réenregistrées en PNG (une image piégée ne passe pas) ;
- SVG nettoyé : pas de DOCTYPE ni d'entité, ni script, foreignObject,
  attribut on*, lien externe ou javascript:, ni url() hors du document.

L'affichage ne déclenche jamais de téléchargement : la page ne demande un
logo que si la fiche en a un (`logo_fichier`), et la récupération tourne en
tâche de fond.
"""
from __future__ import annotations

import io
import os
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from typing import Optional

from config import UPLOAD_DIR
from app.services.prospects_icones import (_SansRedirectionInterne, hote_du_site, hote_public, type_image)

DOSSIER = os.path.join(UPLOAD_DIR, "prospects_logos")
DELAI_S = 4
MAX_PAGE = 512 * 1024
MAX_IMAGE = 1024 * 1024
MAX_UPLOAD = 2 * 1024 * 1024
COTE_MAX = 256
UA = "Mozilla/5.0 (compatible; MySifa-logo)"


# ── Réseau ─────────────────────────────────────────────────────────────

def _lire(url: str, maxi: int) -> tuple[Optional[bytes], str]:
    """(octets, url finale) — None si refusé, trop gros ou en échec."""
    hote = hote_du_site(url)
    if not hote or not hote_public(hote):
        return None, url
    ouvreur = urllib.request.build_opener(_SansRedirectionInterne())
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,image/*;q=0.9,*/*;q=0.5"})
    try:
        with ouvreur.open(req, timeout=DELAI_S) as r:
            data = r.read(maxi + 1)
            fin = r.geturl()
    except Exception:
        return None, url
    if not data or len(data) > maxi:
        return None, url
    return data, fin


# ── Candidats dans la page d'accueil ───────────────────────────────────

class _Candidats(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.logos: list[str] = []
        self.touch: list[str] = []
        self.og: list[str] = []
        self.icones: list[str] = []
        self.base = ""

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "base" and a.get("href"):
            self.base = a["href"]
        elif tag == "link":
            rel = a.get("rel", "").lower()
            href = a.get("href", "")
            if not href:
                return
            if "apple-touch-icon" in rel:
                self.touch.append(href)
            elif "icon" in rel:
                self.icones.append(href)
        elif tag == "meta":
            if a.get("property", a.get("name", "")).lower() in ("og:image", "og:logo") and a.get("content"):
                self.og.append(a["content"])
        elif tag == "img" and len(self.logos) < 6:
            src = a.get("src") or a.get("data-src") or ""
            indices = " ".join((a.get("class", ""), a.get("id", ""), a.get("alt", ""), src)).lower()
            if src and "logo" in indices and not src.startswith("data:"):
                self.logos.append(src)


def candidats(html: str, url_page: str) -> list[str]:
    """Adresses d'images à essayer, dans l'ordre de préférence."""
    p = _Candidats()
    try:
        p.feed(html[:MAX_PAGE])
    except Exception:
        pass
    base = urllib.parse.urljoin(url_page, p.base) if p.base else url_page
    og = [u for u in p.og if "logo" in u.lower()]
    brut = p.logos + p.touch + og + p.icones + ["/favicon.ico"]
    out: list[str] = []
    for u in brut:
        absu = urllib.parse.quote(urllib.parse.urljoin(base, u.strip()), safe=":/?&=%#@+,;~!$'()*[]")
        if absu.startswith(("http://", "https://")) and absu not in out:
            out.append(absu)
    return out[:10]


# ── Contrôle et normalisation d'une image ──────────────────────────────

_SVG_INTERDITS = {"script", "foreignobject", "iframe", "object", "embed", "audio", "video", "animate", "set",
                  "animatemotion", "animatetransform", "handler", "listener"}
_XLINK = "{http://www.w3.org/1999/xlink}href"


def nettoyer_svg(octets: bytes) -> Optional[bytes]:
    """SVG débarrassé de tout ce qui peut exécuter ou appeler l'extérieur, ou None."""
    try:
        texte = octets.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return None
    if re.search(r"<!(DOCTYPE|ENTITY)", texte, re.I):
        return None
    try:
        racine = ET.fromstring(texte)
    except ET.ParseError:
        return None
    if not racine.tag.lower().endswith("svg"):
        return None
    for parent in racine.iter():
        for enfant in list(parent):
            if enfant.tag.split("}")[-1].lower() in _SVG_INTERDITS:
                parent.remove(enfant)
    for el in racine.iter():
        for k in list(el.attrib):
            nom = k.split("}")[-1].lower()
            v = el.attrib[k]
            if nom.startswith("on"):
                del el.attrib[k]
            elif nom == "href" or k == _XLINK:
                if not v.strip().startswith("#"):
                    del el.attrib[k]
            elif "url(" in v.lower() and not re.fullmatch(r"\s*url\(\s*#[\w-]+\s*\)\s*", v, re.I):
                del el.attrib[k]
            elif "javascript:" in v.lower():
                del el.attrib[k]
        if el.tag.split("}")[-1].lower() == "style" and el.text and ("url(" in el.text.lower() or "@import" in el.text.lower()):
            el.text = ""
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
    return ET.tostring(racine, encoding="utf-8")


def normaliser(octets: bytes) -> Optional[tuple[bytes, str]]:
    """(octets sûrs, extension) — None si ce n'est pas une image acceptable."""
    if octets.lstrip()[:5].lower() in (b"<?xml", b"<svg ") or octets.lstrip()[:4].lower() == b"<svg":
        propre = nettoyer_svg(octets)
        return (propre, "svg") if propre and len(propre) <= MAX_IMAGE else None
    mime = type_image(octets)
    if not mime:
        return None
    try:
        from PIL import Image
    except Exception:
        # Sans Pillow : l'image reconnue est gardée telle quelle, taille bornée.
        return octets, {"image/png": "png", "image/x-icon": "ico", "image/gif": "gif", "image/jpeg": "jpg", "image/webp": "webp"}[mime]
    try:
        Image.MAX_IMAGE_PIXELS = 40_000_000
        im = Image.open(io.BytesIO(octets))
        if getattr(im, "n_frames", 1) > 1:
            im.seek(0)
        if mime == "image/x-icon":
            # La plus grande taille contenue dans l'ICO.
            tailles = sorted(im.info.get("sizes") or [], key=lambda s: s[0] * s[1])
            if tailles:
                im.size = tailles[-1]
        im = im.convert("RGBA")
        if im.width < 16 or im.height < 16:
            return None
        im.thumbnail((COTE_MAX, COTE_MAX))
        sortie = io.BytesIO()
        im.save(sortie, "PNG", optimize=True)
        return sortie.getvalue(), "png"
    except Exception:
        return None


def taille_ok(png_ou_svg: bytes, ext: str) -> bool:
    """Écarte les icônes trop petites pour servir de logo (favicon 16 px) quand mieux existe."""
    if ext == "svg":
        return True
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(png_ou_svg))
        return min(im.size) >= 48
    except Exception:
        return True


# ── Récupération et stockage ───────────────────────────────────────────

def recuperer(site: str, delai_total: float = 15.0) -> Optional[tuple[bytes, str]]:
    """Logo du site : (octets, extension) ou None. Ne lève jamais ; s'arrête
    au bout de `delai_total` secondes, quel que soit le nombre de candidats."""
    import time
    fin_au = time.monotonic() + delai_total
    hote = hote_du_site(site or "")
    if not hote:
        return None
    url = site if "://" in site else "https://" + site
    page, fin = _lire(url, MAX_PAGE)
    if page is None and url.startswith("https://"):
        page, fin = _lire("http://" + url[8:], MAX_PAGE)
    essais = candidats(page.decode("utf-8", errors="replace"), fin) if page else [f"https://{hote}/favicon.ico"]
    petit = None
    for u in essais:
        if time.monotonic() > fin_au:
            break
        data, _ = _lire(u, MAX_IMAGE)
        if not data:
            continue
        r = normaliser(data)
        if not r:
            continue
        if taille_ok(*r):
            return r
        petit = petit or r       # favicon minuscule : gardé si rien de mieux
    return petit


def chemin(pid: int, ext: str) -> str:
    return os.path.join(DOSSIER, f"{int(pid)}.{ext}")


def enregistrer(pid: int, octets: bytes, ext: str) -> str:
    """Écrit le logo du prospect (remplace l'ancien) ; rend le nom de fichier."""
    os.makedirs(DOSSIER, exist_ok=True)
    supprimer(pid)
    nom = f"{int(pid)}.{ext}"
    with open(os.path.join(DOSSIER, nom), "wb") as f:
        f.write(octets)
    return nom


def supprimer(pid: int) -> None:
    for ext in ("png", "svg", "jpg", "gif", "webp", "ico"):
        try:
            os.remove(chemin(pid, ext))
        except OSError:
            pass


MIMES = {"png": "image/png", "svg": "image/svg+xml", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp", "ico": "image/x-icon"}
