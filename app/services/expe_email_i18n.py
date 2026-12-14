"""MyExpé — textes email RFQ transporteur (FR / EN).

Ce que le transporteur reçoit ne porte que la marque SIFA : c'est SIFA qui
demande un tarif, pas un logiciel. Le nom de la plateforme reste interne.

Le mail dit explicitement que la réponse se saisit sur le portail, en trois
étapes numérotées. Il ne dit PAS qu'une réponse par email ne sera pas traitée :
la phrase a été retirée le 31/08/2026 parce qu'elle sonnait procédurière et
abîmait la relation de proximité avec le transporteur. Les trois étapes
suffisent à indiquer le bon chemin.
"""

from __future__ import annotations

_EXPE_TYPE_FR = {
    "messagerie": "Messagerie",
    "ramasse": "Ramasse",
    "affretement": "Affrètement",
}
_EXPE_TYPE_EN = {
    "messagerie": "Groupage / parcel service",
    "ramasse": "Collection",
    "affretement": "Full truckload",
}

# Type de palette utilise cote devis transporteur (facultatif). Les valeurs
# techniques restent stables ; les libelles sont traduits pour affichage.
_EXPE_PALETTE_FR = {
    "europe": "Palette Europe (EUR/EPAL)",
    "perdue": "Palette perdue",
    "autre": "Autre palette",
    "vrac": "Sans palette (vrac)",
}
_EXPE_PALETTE_EN = {
    "europe": "Euro pallet (EUR/EPAL)",
    "perdue": "One-way pallet",
    "autre": "Other pallet",
    "vrac": "No pallet (bulk)",
}


def expe_type_envoi_label(type_raw: str, lang: str) -> str:
    raw = (type_raw or "messagerie").strip()
    labels = _EXPE_TYPE_EN if lang == "en" else _EXPE_TYPE_FR
    return labels.get(raw, raw)


def expe_type_palette_label(type_raw: str, lang: str) -> str:
    """Libelle du type de palette pour l'email (renvoie chaine vide si non defini)."""
    raw = (type_raw or "").strip().lower()
    if not raw:
        return ""
    labels = _EXPE_PALETTE_EN if lang == "en" else _EXPE_PALETTE_FR
    return labels.get(raw, raw)


def expe_rfq_email_strings(lang: str, *, cp: str, user_nom: str) -> dict[str, str]:
    if lang == "en":
        return {
            "subtitle": "Transport quote request",
            "hello": "Hello,",
            "intro": (
                "<strong style=\"color:#0f172a\">SIFA</strong> (Roubaix, France) is requesting "
                "a transport quote for the shipment below."
            ),
            "cp_label": "Destination postcode",
            "type_label": "Shipment type",
            "weight_label": "Total weight",
            "pallets_label": "Pallets",
            "pallet_type_label": "Pallet type",
            "constraints_label": "Constraints",
            "country_label": "Country",
            "address_label": "Delivery address",
            "how_title": "How to reply",
            "step1": (
                "Click the button below — it opens your personal page, "
                "no account and no password required."
            ),
            "step2": (
                "Enter your <strong style=\"color:#0f172a\">all-in price, excluding VAT</strong> "
                "and your <strong style=\"color:#0f172a\">delivery lead time</strong>."
            ),
            "step3": "Submit. Your quote reaches our shipping department instantly.",
            "cta": "Submit my quote on the portal",
            "copy_link": "If the button does not work, copy this link into your browser:",
            "ask": (
                "Please submit your <strong style=\"color:#0f172a\">best all-in price, excluding VAT</strong> "
                "and <strong style=\"color:#0f172a\">estimated delivery time</strong> on the portal."
            ),
            "allin_title": "All-in price",
            "allin": (
                "Fuel surcharge, other surcharges and ancillary fees (appointment, tail lift, "
                "security, etc.) included. Only VAT is excluded. A price that leaves out the fuel "
                "surcharge cannot be compared with the other quotes."
            ),
            "hint": "It takes less than a minute: price and lead time only.",
            "regards": "Kind regards,",
            "service": "SIFA — Shipping department",
            "footer": "SIFA carrier portal — personal link, do not share.",
            "subject": f"Transport quote request — SIFA Roubaix — {cp}",
            "switch_hint": "Language / Langue",
        }
    return {
        "subtitle": "Demande de tarif transport",
        "hello": "Bonjour,",
        "intro": (
            "<strong style=\"color:#0f172a\">SIFA</strong> (Roubaix) vous sollicite pour établir "
            "un tarif de transport pour l'envoi ci-dessous."
        ),
        "cp_label": "Code postal destination",
        "type_label": "Type d'envoi",
        "weight_label": "Poids total",
        "pallets_label": "Palettes",
        "pallet_type_label": "Type de palette",
        "constraints_label": "Contraintes",
        "country_label": "Pays",
        "address_label": "Adresse de livraison",
        "how_title": "Comment répondre",
        "step1": (
            "Cliquez sur le bouton ci-dessous — il ouvre votre page personnelle, "
            "sans compte ni mot de passe."
        ),
        "step2": (
            "Renseignez votre <strong style=\"color:#0f172a\">prix HT tout compris</strong> "
            "et votre <strong style=\"color:#0f172a\">délai de livraison</strong>."
        ),
        "step3": "Validez. Votre tarif arrive immédiatement au service expéditions.",
        "cta": "Saisir mon tarif sur le portail",
        "copy_link": "Si le bouton ne fonctionne pas, copiez ce lien dans votre navigateur :",
        "ask": (
            "Merci de nous transmettre votre <strong style=\"color:#0f172a\">meilleur tarif HT tout compris</strong> "
            "et le <strong style=\"color:#0f172a\">délai de livraison estimé</strong> sur le portail."
        ),
        "allin_title": "Prix tout compris",
        "allin": (
            "Taxe carburant (gazole), surcharges et frais annexes (prise de rendez-vous, hayon, "
            "sûreté…) inclus. Seule la TVA est exclue. Un prix hors taxe carburant ne peut pas "
            "être comparé aux autres offres."
        ),
        "hint": "La saisie prend moins d'une minute : prix et délai uniquement.",
        "regards": "Cordialement,",
        "service": "SIFA — Service expéditions",
        "footer": "Portail transporteur SIFA — lien personnel, ne pas partager.",
        "subject": f"Demande de tarif transport — SIFA Roubaix — {cp}",
        "switch_hint": "Langue / Language",
    }
