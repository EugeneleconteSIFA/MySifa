"""Emails Outlook (.msg) : lecture sans dépendance, conversion en .eml, aperçu PDF.

Le test fabrique un petit .msg au format Compound File (un vrai mail client
contiendrait des données personnelles) et vérifie qu'on en tire l'en-tête, le
corps et la pièce jointe, au lieu des noms de flux internes.

Lancer : python3 tests/test_outlook_msg.py
"""
import email
import email.policy
import struct
import sys

sys.path.insert(0, ".")
import database  # noqa: F401  (d'abord, toujours)
from app.services.outlook_msg import msg_vers_eml

LIBRE, FIN = 0xFFFFFFFF, 0xFFFFFFFE


def _fabriquer_cfb(arbre) -> bytes:
    """arbre : {nom: bytes | dict} ; un dict est un stockage. Tout tient dans le mini-flux."""
    entrees, mini = [], bytearray()

    def ajouter(nom, contenu):
        i = len(entrees)
        e = {"nom": nom, "type": 1, "enfant": LIBRE, "droite": LIBRE, "debut": 0, "taille": 0}
        entrees.append(e)
        if isinstance(contenu, dict):
            precedent = None
            for n, c in contenu.items():
                j = ajouter(n, c)
                if precedent is None:
                    e["enfant"] = j
                else:
                    entrees[precedent]["droite"] = j
                precedent = j
        else:
            e.update(type=2, debut=len(mini) // 64, taille=len(contenu))
            mini.extend(contenu + b"\x00" * (-len(contenu) % 64))
        return i

    racine = ajouter("Root Entry", arbre)
    entrees[racine]["type"] = 5
    nb_mini = len(mini) // 64
    minifat = []
    for e in entrees:
        if e["type"] == 2 and e["taille"]:
            n = -(-e["taille"] // 64)
            minifat += [e["debut"] + k + 1 for k in range(n - 1)] + [FIN]
    minifat += [LIBRE] * (-len(minifat) % 128)

    rep = b"".join(
        (e["nom"].encode("utf-16le") + b"\x00\x00").ljust(64, b"\x00")
        + struct.pack("<HBB", (len(e["nom"]) + 1) * 2, e["type"], 1)
        + struct.pack("<III", LIBRE, e["droite"], e["enfant"])
        + b"\x00" * 36 + struct.pack("<IQ", e["debut"], e["taille"])
        for e in entrees
    )
    rep += b"\x00" * (-len(rep) % 512)
    nd, nm, ns = len(rep) // 512, len(minifat) * 4 // 512, -(-len(mini) // 512)
    d0, m0, s0 = 1, 1 + nd, 1 + nd + nm
    fat = [0xFFFFFFFD]
    for debut, n in ((d0, nd), (m0, nm), (s0, ns)):
        fat += [debut + k + 1 for k in range(n - 1)] + [FIN]
    fat += [LIBRE] * (128 - len(fat))
    entrees[racine]["debut"], entrees[racine]["taille"] = s0, len(mini)
    # Réécrire la racine maintenant que son début est connu.
    e = entrees[racine]
    rep = ((e["nom"].encode("utf-16le") + b"\x00\x00").ljust(64, b"\x00")
           + struct.pack("<HBB", (len(e["nom"]) + 1) * 2, 5, 1)
           + struct.pack("<III", LIBRE, LIBRE, e["enfant"])
           + b"\x00" * 36 + struct.pack("<IQ", s0, len(mini))) + rep[128:]

    entete = bytearray(512)
    entete[0:8] = bytes.fromhex("d0cf11e0a1b11ae1")
    struct.pack_into("<HHHHH", entete, 0x18, 0x3E, 3, 0xFFFE, 9, 6)
    struct.pack_into("<IIIIIIIII", entete, 0x28, 0, 1, d0, 0, 4096, m0, nm, FIN, 0)
    struct.pack_into("<109I", entete, 0x4C, 0, *([LIBRE] * 108))
    return (bytes(entete) + struct.pack("<128I", *fat) + rep
            + struct.pack(f"<{len(minifat)}I", *minifat)
            + bytes(mini) + b"\x00" * (-len(mini) % 512))


def _u(t):
    return t.encode("utf-16le")


def _msg_exemple() -> bytes:
    filetime = (1765267705 + 11644473600) * 10_000_000  # 09/12/2025 08:08:25 UTC
    props = b"\x00" * 32 + struct.pack("<IIQ", (0x0039 << 16) | 0x0040, 0, filetime)
    return _fabriquer_cfb({
        "__properties_version1.0": props,
        "__substg1.0_0037001F": _u("Avis QM 000200055877 colle débordante"),
        "__substg1.0_0C1A001F": _u("Qualité Client"),
        "__substg1.0_5D01001F": _u("qualite@client.example"),
        "__substg1.0_0E04001F": _u("Commandes"),
        "__substg1.0_1000001F": _u("Bonjour,\r\n\r\nColle hors de l'étiquette, arrêt machine.\r\n"),
        "__attach_version1.0_#00000000": {
            "__properties_version1.0": b"\x00" * 8,
            "__substg1.0_3707001F": _u("photo défaut.jpg"),
            "__substg1.0_370E001F": _u("image/jpeg"),
            "__substg1.0_37010102": b"\xff\xd8\xff\xe0" + b"x" * 100,
        },
    })


def test_conversion():
    brut = msg_vers_eml(_msg_exemple())
    assert brut, "conversion refusée"
    m = email.message_from_bytes(brut, policy=email.policy.default)
    assert m["Subject"] == "Avis QM 000200055877 colle débordante", m["Subject"]
    assert "qualite@client.example" in m["From"] and "Qualité Client" in m["From"], m["From"]
    assert m["To"] == "Commandes"
    assert "09 Dec 2025 08:08:25" in m["Date"], m["Date"]
    assert "arrêt machine" in m.get_body(preferencelist=("plain",)).get_content()
    pjs = list(m.iter_attachments())
    assert [(p.get_filename(), p.get_content_type()) for p in pjs] == [("photo défaut.jpg", "image/jpeg")]
    assert pjs[0].get_payload(decode=True).startswith(b"\xff\xd8\xff")


def test_pas_un_msg():
    assert msg_vers_eml(b"Ceci n'est pas un email Outlook") is None
    assert msg_vers_eml(b"") is None


def test_texte_et_apercu():
    from app.services.qualite_nc_ia import _texte_msg
    t = _texte_msg(_msg_exemple())
    assert t.startswith("De : ") and "Objet : Avis QM" in t and "arrêt machine" in t, t
    assert "__substg1.0" not in t, "les noms de flux internes ne doivent plus sortir"
    assert _texte_msg(b"pas un msg") == ""

    from app.services.nc_pdf_annexes import apercu_pdf
    pdf = apercu_pdf("Avis QM.msg", _msg_exemple(), "application/vnd.ms-outlook", "NC-TEST")
    assert pdf and pdf[:5] == b"%PDF-"


if __name__ == "__main__":
    test_conversion()
    test_pas_un_msg()
    test_texte_et_apercu()
    print("OK")
