"""
Email Outlook (.msg) converti en email standard (.eml), sans dépendance.

Un .msg est un fichier « Compound File Binary » (le format des anciens .doc) :
un petit système de fichiers dont chaque propriété MAPI (objet, expéditeur,
corps, pièces jointes) est un flux. Le lecteur ci-dessous suit la
spécification [MS-CFB], puis [MS-OXMSG] pour retrouver les propriétés.

Pourquoi pas `extract_msg` : la bibliothèque n'est pas installée sur le VPS
et en tire une dizaine d'autres. Sans elle, l'aperçu des NC retombait sur une
lecture « au hasard » des chaînes du fichier et affichait les noms des flux
internes (`__substg1.0_0037001F`…) au lieu du mail (décembre 2026).

Le résultat (`msg_vers_eml`) est un email que le reste de MySifa sait déjà
lire : en-tête, corps texte ou HTML, pièces jointes.
"""
from __future__ import annotations

import email.policy
import email.utils
import re
import struct
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Dict, List, Optional

_SIGNATURE = bytes.fromhex("d0cf11e0a1b11ae1")
_FIN = 0xFFFFFFFE
_LIBRE = 0xFFFFFFFF
_MAX_SECTEURS = 1 << 22  # garde-fou contre une chaîne qui boucle


class _Cfb:
    """Lecture seule d'un Compound File Binary."""

    def __init__(self, data: bytes):
        if data[:8] != _SIGNATURE or len(data) < 512:
            raise ValueError("pas un fichier Outlook")
        self.data = data
        self.ssz = 1 << struct.unpack_from("<H", data, 0x1E)[0]
        self.mssz = 1 << struct.unpack_from("<H", data, 0x20)[0]
        nb_fat, premier_rep = struct.unpack_from("<II", data, 0x2C)
        self.seuil_mini = struct.unpack_from("<I", data, 0x38)[0]
        premier_minifat, nb_minifat, premier_difat, nb_difat = struct.unpack_from("<IIII", data, 0x3C)

        difat = list(struct.unpack_from("<109I", data, 0x4C))
        s, vus = premier_difat, 0
        par_secteur = self.ssz // 4
        while s < 0xFFFFFFFA and vus < max(nb_difat, 1) + 1:
            entrees = struct.unpack_from(f"<{par_secteur}I", data, self._pos(s))
            difat += entrees[:-1]
            s, vus = entrees[-1], vus + 1
        secteurs_fat = [x for x in difat if x < 0xFFFFFFFA][:nb_fat]
        brut = b"".join(self._secteur(x) for x in secteurs_fat)
        self.fat = struct.unpack(f"<{len(brut) // 4}I", brut)

        rep = self._chaine(premier_rep, self.fat, self._secteur)
        self.entrees = [self._entree(rep[i:i + 128]) for i in range(0, len(rep) - 127, 128)]
        racine = self.entrees[0]
        self.mini_flux = self._chaine(racine["debut"], self.fat, self._secteur)[:racine["taille"]]
        if premier_minifat < 0xFFFFFFFA and nb_minifat:
            brut = self._chaine(premier_minifat, self.fat, self._secteur)
            self.minifat = struct.unpack(f"<{len(brut) // 4}I", brut)
        else:
            self.minifat = ()

    def _pos(self, s: int) -> int:
        return (s + 1) * self.ssz

    def _secteur(self, s: int) -> bytes:
        p = self._pos(s)
        return self.data[p:p + self.ssz]

    def _mini_secteur(self, s: int) -> bytes:
        p = s * self.mssz
        return self.mini_flux[p:p + self.mssz]

    @staticmethod
    def _chaine(debut: int, table, lire) -> bytes:
        morceaux, s, n = [], debut, 0
        while s not in (_FIN, _LIBRE) and s < len(table) and n < _MAX_SECTEURS:
            morceaux.append(lire(s))
            s, n = table[s], n + 1
        return b"".join(morceaux)

    @staticmethod
    def _entree(b: bytes) -> dict:
        lg = struct.unpack_from("<H", b, 64)[0]
        nom = b[:max(lg - 2, 0)].decode("utf-16le", "ignore")
        gauche, droite, enfant = struct.unpack_from("<III", b, 68)
        debut, taille = struct.unpack_from("<IQ", b, 116)
        return {"nom": nom, "type": b[66], "gauche": gauche, "droite": droite,
                "enfant": enfant, "debut": debut, "taille": taille & 0xFFFFFFFF}

    def enfants(self, i: int) -> Dict[str, int]:
        """Nom (en majuscules) → index, pour les enfants d'un stockage."""
        out: Dict[str, int] = {}
        pile, vus = [self.entrees[i]["enfant"]], set()
        while pile:
            j = pile.pop()
            if j >= len(self.entrees) or j in vus:
                continue
            vus.add(j)
            e = self.entrees[j]
            out[e["nom"].upper()] = j
            pile += [e["gauche"], e["droite"]]
        return out

    def lire(self, i: int) -> bytes:
        e = self.entrees[i]
        if e["taille"] < self.seuil_mini:
            return self._chaine(e["debut"], self.minifat, self._mini_secteur)[:e["taille"]]
        return self._chaine(e["debut"], self.fat, self._secteur)[:e["taille"]]


class _Objet:
    """Un stockage MAPI : le message, une pièce jointe."""

    def __init__(self, cfb: _Cfb, index: int, entete_props: int):
        self.cfb, self.index = cfb, index
        self.flux = cfb.enfants(index)
        self.fixes: Dict[int, bytes] = {}
        i = self.flux.get("__PROPERTIES_VERSION1.0")
        if i is not None:
            brut = cfb.lire(i)
            for p in range(entete_props, len(brut) - 15, 16):
                tag = struct.unpack_from("<I", brut, p)[0]
                self.fixes[tag] = brut[p + 8:p + 16]

    def binaire(self, prop: int) -> Optional[bytes]:
        i = self.flux.get(f"__SUBSTG1.0_{prop:04X}0102")
        return self.cfb.lire(i) if i is not None else None

    def texte(self, prop: int) -> str:
        i = self.flux.get(f"__SUBSTG1.0_{prop:04X}001F")
        if i is not None:
            return self.cfb.lire(i).decode("utf-16le", "ignore").rstrip("\x00").strip()
        i = self.flux.get(f"__SUBSTG1.0_{prop:04X}001E")
        if i is not None:
            return self.cfb.lire(i).decode("cp1252", "ignore").rstrip("\x00").strip()
        return ""

    def entier(self, prop: int) -> Optional[int]:
        v = self.fixes.get((prop << 16) | 0x0003)
        return struct.unpack_from("<i", v)[0] if v else None

    def date(self, prop: int) -> Optional[datetime]:
        v = self.fixes.get((prop << 16) | 0x0040)
        if not v:
            return None
        ft = struct.unpack_from("<Q", v)[0]
        if not ft:
            return None
        try:
            return datetime(1601, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=ft // 10)
        except OverflowError:
            return None


def _sur_une_ligne(v: str) -> str:
    return " ".join(str(v or "").split())


def _adresse(nom: str, *adresses: str) -> str:
    adr = next((a for a in adresses if "@" in (a or "")), "")
    nom = _sur_une_ligne(nom)
    if adr:
        return email.utils.formataddr((nom, _sur_une_ligne(adr))) if nom and nom != adr else adr
    return nom


def _date_entete(m: _Objet) -> str:
    entetes = m.texte(0x007D)  # en-têtes Internet d'origine, quand le mail est arrivé par SMTP
    trouve = re.search(r"^Date:\s*(.+)$", entetes, re.M | re.I)
    if trouve:
        return _sur_une_ligne(trouve.group(1))
    d = m.date(0x0039) or m.date(0x0E06)  # envoi par le client, sinon remise
    return email.utils.format_datetime(d) if d else ""


def _html(brut: Optional[bytes]) -> str:
    if not brut:
        return ""
    jeu = re.search(rb'charset\s*=\s*["\']?([A-Za-z0-9_\-]+)', brut[:4000])
    for enc in ([jeu.group(1).decode("ascii", "ignore")] if jeu else []) + ["utf-8", "cp1252"]:
        try:
            return brut.decode(enc)
        except (LookupError, UnicodeDecodeError):
            continue
    return brut.decode("utf-8", "ignore")


def _poser(msg: EmailMessage, cle: str, valeur: str) -> None:
    valeur = _sur_une_ligne(valeur)
    if not valeur:
        return
    try:
        msg[cle] = valeur
    except Exception:
        # Adresse Exchange (« /O=EXCHANGELABS/… ») ou nom exotique refusé par le
        # contrôle des en-têtes : on garde le texte, sans le structurer.
        try:
            msg[cle] = valeur.replace("<", "(").replace(">", ")").replace(",", " ")
        except Exception:
            pass


def _pieces(cfb: _Cfb, racine: int) -> List[tuple]:
    out = []
    flux = cfb.enfants(racine)
    noms = sorted(n for n in flux if n.startswith("__ATTACH_VERSION1.0_#"))
    for n in noms:
        pj = _Objet(cfb, flux[n], 8)
        contenu = pj.binaire(0x3701)
        if contenu is None:
            continue  # message joint (méthode 5) ou objet OLE : pas de fichier à rendre
        nom = pj.texte(0x3707) or pj.texte(0x3704) or pj.texte(0x3001) or "piece_jointe"
        mime = pj.texte(0x370E) or "application/octet-stream"
        out.append((nom, contenu, mime))
    return out


def msg_vers_eml(data: bytes) -> Optional[bytes]:
    """Le .msg sous forme d'email standard, ou None s'il n'est pas lisible."""
    try:
        cfb = _Cfb(data)
        m = _Objet(cfb, 0, 32)
    except Exception:
        return None
    if not m.flux:
        return None

    msg = EmailMessage(policy=email.policy.default)
    _poser(msg, "From", _adresse(m.texte(0x0C1A) or m.texte(0x0042),
                                 m.texte(0x5D01), m.texte(0x0C1F), m.texte(0x0065), m.texte(0x0042)))
    _poser(msg, "To", m.texte(0x0E04))
    _poser(msg, "Cc", m.texte(0x0E03))
    _poser(msg, "Date", _date_entete(m))
    _poser(msg, "Subject", m.texte(0x0037))

    texte, html = m.texte(0x1000), _html(m.binaire(0x1013))
    if texte:
        msg.set_content(texte)
        if html:
            msg.add_alternative(html, subtype="html")
    elif html:
        msg.set_content(html, subtype="html")
    else:
        msg.set_content("")

    for nom, contenu, mime in _pieces(cfb, 0):
        maintype, _, subtype = mime.partition("/")
        if not subtype or "/" in subtype:
            maintype, subtype = "application", "octet-stream"
        try:
            msg.add_attachment(contenu, maintype=maintype, subtype=subtype,
                               filename=_sur_une_ligne(nom))
        except Exception:
            continue
    try:
        return msg.as_bytes()
    except Exception:
        return None
