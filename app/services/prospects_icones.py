"""
MyAO › Prospects — garde-fous réseau et reconnaissance d'images, partagés par
la récupération des logos (prospects_logos.py).

Le navigateur ne va jamais chercher une image chez le prospect : le serveur la
télécharge et la sert lui-même (même logique que le fond de carte).

Garde-fous :
- seuls http/https, sur le port par défaut ;
- l'hôte est résolu et refusé s'il pointe vers une adresse privée, locale ou
  réservée (une fiche saisie à la main ne doit pas faire appeler le réseau
  interne par le serveur) ;
- images reconnues à leurs premiers octets (PNG, ICO, GIF, JPEG, WebP).
"""
from __future__ import annotations

import ipaddress
import re
import socket
import urllib.parse
import urllib.request
from typing import Optional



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
