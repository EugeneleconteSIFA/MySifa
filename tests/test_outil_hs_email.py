"""
Email au signalement d'un outil HS (11/12/2026).

- seules les natures de OUTIL_HS_EMAIL_NATURES font partir un email ;
- il part vers OUTIL_HS_EMAIL_A, depuis OUTIL_HS_EMAIL_DE (boîte production) ;
- le corps dit quel outil, le motif, la machine, le dossier, et échappe tout ;
- sur v1, il ne part qu'à SUPPORT_TO_EMAIL, avec les vrais destinataires rappelés ;
- une erreur d'envoi ne remonte jamais.

Lancer : python3 tests/test_outil_hs_email.py
"""
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

import database  # noqa: E402,F401  — d'abord, toujours (CLAUDE.md)
import config  # noqa: E402
from app.services import email_service, outils_hs_email  # noqa: E402

FAIL = []


def verif(cond, msg):
    print(("ok   " if cond else "KO   ") + msg)
    if not cond:
        FAIL.append(msg)


class _FilImmediat:
    """Remplace threading.Thread : l'envoi se fait tout de suite."""
    def __init__(self, target=None, args=(), **_):
        self.target, self.args = target, args

    def start(self):
        self.target(*self.args)


envois = []


def _faux_envoi(to, subject, html_body, reply_to=None, cc=None, attachments=None, from_upn=None):
    envois.append({"a": list(to), "sujet": subject, "html": html_body, "de": from_upn})
    return True


outils_hs_email.threading.Thread = _FilImmediat
email_service.send_email = _faux_envoi
verif({"plaque", "cliche"} <= set(config.OUTIL_HS_EMAIL_NATURES), "par défaut : plaques et clichés")
config.OUTIL_HS_EMAIL_NATURES = ["plaque", "cliche"]
config.OUTIL_HS_EMAIL_A = ["fmehdi@sifa.pro", "laboratoire@sifa.pro"]
config.OUTIL_HS_EMAIL_DE = "production@sifa.pro"
config.SUPPORT_TO_EMAIL = "support@exemple.test"

CHAMPS = dict(type_cle="plaque", type_label="Plaque", numero="2919", libelle="Rond 40 <x>",
              motif="Lame ébréchée & bavure", qui="Tony", le="2026-12-11T09:42:00",
              machine="Cohésio 1", dossier="9932980 - L15", depuis="saisie")

# Nature concernée
verif(outils_hs_email.concerne("plaque"), "une plaque fait partir un email")
verif(outils_hs_email.concerne("cliche"), "un cliché aussi")
verif(not outils_hs_email.concerne("contre_partie"), "une contre-partie n'en fait pas partir")
verif(not outils_hs_email.concerne(None), "sans nature, rien")

# Envoi en production
config.IS_STAGING = False
outils_hs_email.prevenir(**CHAMPS)
verif(len(envois) == 1, "un seul email")
e = envois[-1]
verif(e["a"] == ["fmehdi@sifa.pro", "laboratoire@sifa.pro"], "destinataires : fmehdi et laboratoire")
verif(e["de"] == "production@sifa.pro", "expéditeur : la boîte production")
verif(e["sujet"] == "HS : Plaque 2919", "sujet : quelle plaque")
for attendu in ("Plaque 2919", "Lame ébréchée &amp; bavure", "Cohésio 1", "9932980 - L15",
                "Tony", "11/12/2026 à 09:42", "Rond 40 &lt;x&gt;",
                "/prod?page=outils&amp;nature=plaque&amp;outil=2919"):
    verif(attendu in e["html"], f"le corps contient {attendu!r}")
verif("<x>" not in e["html"], "la désignation est échappée")

# Autre nature : rien
outils_hs_email.prevenir(**{**CHAMPS, "type_cle": "contre_partie", "type_label": "Contre-partie"})
verif(len(envois) == 1, "une contre-partie HS n'envoie rien")

# Cliché : numéro à barre oblique
outils_hs_email.prevenir(**{**CHAMPS, "type_cle": "cliche", "type_label": "Cliché", "numero": "332/0002"})
verif(envois[-1]["sujet"] == "HS : Cliché 332/0002", "sujet : quel cliché")
verif("nature=cliche&amp;outil=332%2F0002" in envois[-1]["html"] or "nature=cliche&amp;outil=332/0002" in envois[-1]["html"], "lien vers la fiche du cliché")

# Sans motif
outils_hs_email.prevenir(**{**CHAMPS, "motif": None})
verif("Non précisé" in envois[-1]["html"], "sans motif : « Non précisé »")

# Sur v1
config.IS_STAGING = True
outils_hs_email.prevenir(**CHAMPS)
e = envois[-1]
verif(e["a"] == ["support@exemple.test"], "sur v1 : seulement SUPPORT_TO_EMAIL")
verif(e["sujet"].startswith("[v1] "), "sur v1 : sujet marqué")
verif("fmehdi@sifa.pro, laboratoire@sifa.pro" in e["html"], "sur v1 : vrais destinataires rappelés")
config.IS_STAGING = False

# Erreur d'envoi : rien ne remonte
def _envoi_casse(*a, **k):
    raise RuntimeError("serveur de messagerie absent")
email_service.send_email = _envoi_casse
try:
    outils_hs_email.prevenir(**CHAMPS)
    verif(True, "une erreur d'envoi ne remonte pas")
except Exception:
    verif(False, "une erreur d'envoi ne remonte pas")

# Personne à prévenir : rien
config.OUTIL_HS_EMAIL_A = []
verif(not outils_hs_email.concerne("plaque"), "sans destinataire, coupé")

print()
print("ÉCHECS : " + str(len(FAIL)) if FAIL else "Tout est bon.")
sys.exit(1 if FAIL else 0)
