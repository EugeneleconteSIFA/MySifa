"""Email au signalement d'un outil HS (décision du 11/12/2026).

Quand un opérateur signale une plaque ou un cliché HS — en saisie prod, à tout
moment ou au démontage, ou depuis la fiche de l'outil dans MyProd — un email part
tout de suite vers ceux qui la refont (`OUTIL_HS_EMAIL_A`), depuis la boîte de
la production (`OUTIL_HS_EMAIL_DE`). Natures concernées : `OUTIL_HS_EMAIL_NATURES`.

Jamais bloquant : l'envoi part dans un fil à part, après l'enregistrement, et
une erreur n'est que journalisée — le signalement, lui, est déjà en base.

Sur v1 (staging), l'email part vers `SUPPORT_TO_EMAIL` seulement, avec les
vrais destinataires rappelés : tester ne doit pas prévenir l'atelier pour rien.
"""

from __future__ import annotations

import html
import logging
import threading
import urllib.parse
from typing import List, Optional

logger = logging.getLogger(__name__)


def _destinataires() -> List[str]:
    from config import OUTIL_HS_EMAIL_A
    return list(OUTIL_HS_EMAIL_A or [])


def concerne(type_cle: Optional[str]) -> bool:
    """La nature fait partir un email, et quelqu'un doit le recevoir."""
    from config import OUTIL_HS_EMAIL_NATURES
    return bool(type_cle) and type_cle in (OUTIL_HS_EMAIL_NATURES or []) and bool(_destinataires())


def construire(*, type_label: str, type_cle: str, numero: str, libelle: Optional[str],
               motif: Optional[str], qui: Optional[str], le: Optional[str],
               machine: Optional[str] = None, dossier: Optional[str] = None,
               depuis: str = "saisie") -> dict:
    """Sujet et corps HTML. Séparé de l'envoi pour être testé."""
    from config import public_base_url
    from app.services.email_service import _email_detail_table, email_mysifa_layout

    nom = f"{type_label} {numero}".strip()
    e = html.escape
    lignes = [("Outil", e(nom))]
    if libelle and str(libelle).strip() and str(libelle).strip() != str(numero).strip():
        lignes.append(("Désignation", e(str(libelle).strip())))
    lignes.append(("Motif", e(motif) if motif else "<span style=\"color:#64748b;font-weight:400\">Non précisé</span>"))
    if machine:
        lignes.append(("Machine", e(machine)))
    if dossier:
        lignes.append(("Dossier", e(dossier)))
    if qui:
        lignes.append(("Signalé par", e(qui)))
    if le:
        lignes.append(("Le", e(_date_fr(le))))
    lignes.append(("Signalé depuis", "Saisie de production" if depuis == "saisie" else "MyProd › Outils"))

    lien = (public_base_url().rstrip("/") + "/prod?page=outils&nature="
            + urllib.parse.quote(type_cle) + "&outil=" + urllib.parse.quote(str(numero)))
    corps = (
        f"<p style=\"margin:0 0 18px;font-size:15px;color:#0f172a\">"
        f"<b>{e(nom)}</b> : signalement HS.</p>"
        + _email_detail_table(lignes)
    )
    return {
        "sujet": f"HS : {nom}",
        "html": email_mysifa_layout(
            subtitle="Outil signalé HS",
            body_html=corps,
            cta_href=lien,
            cta_label="Ouvrir la fiche de l'outil",
        ),
    }


def _date_fr(iso: str) -> str:
    s = str(iso or "")
    if len(s) >= 16 and s[4] == "-" and s[7] == "-":
        return f"{s[8:10]}/{s[5:7]}/{s[0:4]} à {s[11:16]}"
    return s


def prevenir(**champs) -> None:
    """Envoie l'email dans un fil à part. Ne lève jamais."""
    if not concerne(champs.get("type_cle")):
        return
    try:
        message = construire(**champs)
    except Exception:
        logger.exception("email HS : construction impossible")
        return
    threading.Thread(target=_envoyer, args=(message,), name="outil-hs-email", daemon=True).start()


def _envoyer(message: dict) -> None:
    try:
        from config import IS_STAGING, OUTIL_HS_EMAIL_DE, SUPPORT_TO_EMAIL
        from app.services.email_service import send_email
        a = _destinataires()
        sujet, corps = message["sujet"], message["html"]
        if IS_STAGING:
            sujet = "[v1] " + sujet
            corps = (f"<p style=\"font-size:13px;color:#64748b\">Test v1 — en production, "
                     f"cet email part à {html.escape(', '.join(a))}.</p>" + corps)
            a = [SUPPORT_TO_EMAIL]
        if not send_email(a, sujet, corps, from_upn=(OUTIL_HS_EMAIL_DE or None)):
            logger.warning("email HS non envoyé : %s", sujet)
    except Exception:
        logger.exception("email HS : envoi impossible")
