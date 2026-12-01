"""
MyAO › Prospects — icône du site d'un prospect, servie par le VPS.

Le navigateur ne va jamais chercher l'icône chez le prospect : le serveur la
télécharge une fois, la garde dans `data/uploads/prospects_icones/`, puis la
sert lui-même (même logique que le fond de carte : rien d'externe côté page).

Garde-fous :
- seuls http/https, sur le port par défaut ;
- l'hôte est résolu et refusé s'il pointe vers une adresse privée, locale ou
  réservée (une fiche saisie à la main ne doit pas faire appeler le réseau
  interne par le serveur) ;
- 64 Ko au plus, 4 s au plus, et uniquement PNG, ICO, GIF, JPEG ou WebP
  reconnus à leurs premiers octets (jamais de SVG, qui peut porter du script) ;
- un échec est mémorisé (fichier `.absent`) pour ne pas réessayer à chaque
  affichage ; il expire après 7 jours.
"""
from __future__ import annotations

import ipaddress
import os
import re
import socket
import time
import urllib.parse
import urllib.request
from typing import Optional

from config import UPLOAD_DIR

DOSSIER = os.path.join(UPLOAD_DIR, "prospects_icones")
MAX_OCTETS = 64 * 1024
DELAI_S = 4
ABSENT_EXPIRE_S = 7 * 24 * 3600

_SIGNATURES = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\x00\x00\x01\x00", "image/x-icon"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
    (b"\xff\xd8\xff", "image/jpeg"),
)


def type_image(octets: bytes) -> Optional[str]:
    for sig, mime in _SIGNATURES:
        if octets.startswith(sig):
            return mime
    if octets[:4] == b"RIFF" and octets[8:12] == b"WEBP":
        return "image/webp"
    return None


def hote_du_site(site: str) -> Optional[str]:
    try:
        u = urllib.parse.urlsplit(site if "://" in site else "https://" + site)
    except ValueError:
        return None
    if u.scheme not in ("http", "https") or not u.hostname or u.port not in (None, 80, 443):
        return None
    hote = u.hostname.lower().rstrip(".")
    if not re.fullmatch(r"[a-z0-9.-]{1,253}", hote) or "." not in hote:
        return None
    return hote


def hote_public(hote: str) -> bool:
    try:
        infos = socket.getaddrinfo(hote, 443, proto=socket.IPPROTO_TCP)
    except OSError:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
                or ip.is_multicast or ip.is_unspecified):
            return False
    return bool(infos)


class _SansRedirectionInterne(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        hote = hote_du_site(newurl)
        if not hote or not hote_public(hote):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _telecharger(url: str) -> Optional[bytes]:
    ouvreur = urllib.request.build_opener(_SansRedirectionInterne())
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; icone)"})
    try:
        with ouvreur.open(req, timeout=DELAI_S) as r:
            data = r.read(MAX_OCTETS + 1)
    except Exception:
        return None
    if not data or len(data) > MAX_OCTETS:
        return None
    return data


def chemin_cache(hote: str) -> str:
    return os.path.join(DOSSIER, hote.replace("/", "_"))


def icone(site: str) -> Optional[tuple[bytes, str]]:
    """(octets, type MIME) de l'icône du site, ou None."""
    hote = hote_du_site(site or "")
    if not hote:
        return None
    os.makedirs(DOSSIER, exist_ok=True)
    base = chemin_cache(hote)
    if os.path.exists(base + ".img"):
        data = open(base + ".img", "rb").read()
        mime = type_image(data)
        return (data, mime) if mime else None
    if os.path.exists(base + ".absent") and time.time() - os.path.getmtime(base + ".absent") < ABSENT_EXPIRE_S:
        return None
    data = None
    if hote_public(hote):
        for url in (f"https://{hote}/favicon.ico", f"https://{hote}/apple-touch-icon.png", f"http://{hote}/favicon.ico"):
            d = _telecharger(url)
            if d and type_image(d):
                data = d
                break
    if not data:
        open(base + ".absent", "w").close()
        return None
    with open(base + ".img", "wb") as f:
        f.write(data)
    return data, type_image(data)
