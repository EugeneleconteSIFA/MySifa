"""
MyAO › Prospects — doublons, homonymes et fusion de fiches.

Fonctions pures (aucun accès base) : testées seules.

- `doublons(fiche, existants)` : les prospects déjà en base qui ressemblent à
  une fiche qu'on s'apprête à créer, avec la raison. Trois signaux :
  même domaine web (le plus sûr), nom proche, même groupe. Les homonymes
  sont fréquents (Soontomax Shanghai / Taishan, M E X Oman / Dubaï) : la
  page montre les candidats et laisse choisir entre fusionner et créer.
- `fusionner(base, propose)` : complète une fiche existante par une fiche
  proposée (IA ou import) sans rien écraser de ce qu'un humain a saisi :
  un champ texte vide est rempli, une liste reçoit les éléments nouveaux.
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from typing import Iterable, Optional
from urllib.parse import urlsplit

# Mots de forme juridique ou génériques, sans valeur pour reconnaître une société.
_VIDES = {
    "co", "ltd", "limited", "inc", "corp", "corporation", "company", "sa", "sas", "sarl", "srl", "spa", "gmbh", "ag",
    "bv", "nv", "llc", "plc", "pvt", "private", "group", "groupe", "the", "and", "et", "de", "du", "la", "le",
    "industries", "industry", "industrial", "international", "trading", "new", "material", "materials",
}

_LISTES = ("entites_liees", "catalogue", "certifications", "salons")
_CONTACTS = ("emails", "telephones", "linkedin")
_TEXTES = ("groupe", "pays", "code_pays", "ville", "adresse", "site_web", "activite", "pertinence_sifa", "incertitudes", "domaine_code")


def _sans_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def mots(nom: str) -> list[str]:
    s = _sans_accents((nom or "").lower())
    return [m for m in re.findall(r"[a-z0-9]+", s) if m not in _VIDES and len(m) > 1]


def domaine_web(site: str) -> str:
    if not site:
        return ""
    try:
        h = urlsplit(site if "://" in site else "https://" + site).hostname or ""
    except ValueError:
        return ""
    h = h.lower()
    return h[4:] if h.startswith("www.") else h


def proximite_nom(a: str, b: str) -> float:
    """0..1 : ressemblance de deux raisons sociales, formes juridiques ôtées."""
    ma, mb = mots(a), mots(b)
    if not ma or not mb:
        return 0.0
    ja = len(set(ma) & set(mb)) / len(set(ma) | set(mb))
    ratio = difflib.SequenceMatcher(None, " ".join(ma), " ".join(mb)).ratio()
    return max(ja, ratio)


def doublons(fiche: dict, existants: Iterable[dict], exclure: Optional[int] = None, seuil: float = 0.6) -> list[dict]:
    """Candidats triés du plus probable au moins probable : [{id, nom, ville, pays, raisons, score}]."""
    web = domaine_web(fiche.get("site_web") or "")
    groupe = (fiche.get("groupe") or "").strip().lower()
    premier = (mots(fiche.get("nom") or "") or [""])[0]
    out = []
    for p in existants:
        if exclure is not None and p.get("id") == exclure:
            continue
        raisons, score = [], 0.0
        if web and domaine_web(p.get("site_web") or "") == web:
            raisons.append("même site web")
            score += 1.0
        prox = proximite_nom(fiche.get("nom") or "", p.get("nom") or "")
        if prox >= seuil:
            raisons.append("nom proche")
            score += prox
        elif premier and len(premier) >= 4 and premier == (mots(p.get("nom") or "") or [""])[0]:
            raisons.append("même nom de marque")
            score += 0.5
        if groupe and groupe == (p.get("groupe") or "").strip().lower():
            raisons.append("même groupe")
            score += 0.4
        if raisons:
            def differe(k):
                a, b = (fiche.get(k) or "").strip().lower(), (p.get(k) or "").strip().lower()
                return bool(a and b and a != b)
            homonyme = differe("pays") or differe("ville")
            out.append({"id": p.get("id"), "nom": p.get("nom"), "ville": p.get("ville"), "pays": p.get("pays"),
                        "raisons": raisons, "score": round(score, 2),
                        # Même marque ailleurs : probablement une autre entité du groupe, pas un doublon.
                        "homonyme": homonyme})
    out.sort(key=lambda c: -c["score"])
    return out[:8]


def _union(a: list, b: list, n: int = 40) -> list:
    vus = {str(x).strip().lower() for x in a}
    out = list(a)
    for x in b or []:
        k = str(x).strip().lower()
        if k and k not in vus:
            out.append(x)
            vus.add(k)
    return out[:n]


def fusionner(base: dict, propose: dict) -> tuple[dict, list[str]]:
    """(fiche complétée, champs complétés). `base` l'emporte toujours quand il a une valeur."""
    out = dict(base)
    nouveaux: list[str] = []
    for k in _TEXTES:
        if not (base.get(k) or "") and (propose.get(k) or ""):
            out[k] = propose[k]
            nouveaux.append(k)
    for k in ("lat", "lon"):
        if base.get(k) is None and propose.get(k) is not None:
            out[k] = propose[k]
            if k == "lat":
                nouveaux.append("coordonnees")
    for k in _LISTES:
        avant = list(base.get(k) or [])
        out[k] = _union(avant, propose.get(k) or [])
        if len(out[k]) > len(avant):
            nouveaux.append(k)
    cb, cp = dict(base.get("contacts") or {}), propose.get("contacts") or {}
    contacts = {}
    ajout = False
    for k in _CONTACTS:
        contacts[k] = _union(list(cb.get(k) or []), cp.get(k) or [], 20)
        ajout = ajout or len(contacts[k]) > len(cb.get(k) or [])
    noms = {str(x.get("nom") or "").lower() for x in cb.get("personnes") or []}
    contacts["personnes"] = list(cb.get("personnes") or []) + [
        x for x in cp.get("personnes") or [] if str(x.get("nom") or "").lower() not in noms][:20]
    ajout = ajout or len(contacts["personnes"]) > len(cb.get("personnes") or [])
    out["contacts"] = contacts
    if ajout:
        nouveaux.append("contacts")
    urls = {str(s.get("url")) for s in base.get("sources") or []}
    out["sources"] = list(base.get("sources") or []) + [s for s in propose.get("sources") or [] if str(s.get("url")) not in urls][:30]
    if len(out["sources"]) > len(base.get("sources") or []):
        nouveaux.append("sources")
    # La confiance d'une fiche vérifiée par une source officielle peut monter, jamais descendre.
    ordre = {"basse": 0, "moyenne": 1, "haute": 2}
    if ordre.get(propose.get("confiance"), -1) > ordre.get(base.get("confiance"), -1):
        out["confiance"] = propose["confiance"]
        nouveaux.append("confiance")
    return out, nouveaux


def incomplete(p: dict) -> list[str]:
    """Champs visés par le complément en masse qui manquent à une fiche."""
    c = p.get("contacts") or {}
    manque = []
    if not p.get("catalogue"):
        manque.append("catalogue")
    if not (c.get("emails") or c.get("telephones") or c.get("personnes")):
        manque.append("contacts")
    if not p.get("certifications"):
        manque.append("certifications")
    if not p.get("sources"):
        manque.append("sources")
    return manque
