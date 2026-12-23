# -*- coding: utf-8 -*-
"""MyCompta — Import Factor : relevés du factor → écritures à coller dans CW.

Un relevé = (code vendeur, codification du compte de l'écriture). Il est
reconnu dans les colonnes du fichier, jamais dans son nom. Son journal et son
compte de centralisation viennent de la table `compta_releves_factor`.

Chaque ligne du factor donne deux écritures : le compte de l'opération
(acheteur, sinon table des comptes) et la centralisation, montants inversés.

Fonctions pures : le routeur (app/routers/compta.py) lit la base et les
fichiers, ce module calcule.
"""
import re
import unicodedata
from collections import Counter
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

COLONNES = {
    "code": "Code vendeur",
    "date": "Date comptable de l'écriture",
    "lib": "Libellé condensé",
    "debit": "Montant du débit",
    "credit": "Montant du crédit",
    "acheteur": "Données de l'acheteur concerné par l'opération",
    "complement": "Complément sur l'acheteur concerné par l'opération",
    "codif": "Codification du compte de l'écriture",
}

# Le factor tronque les raisons sociales, et la longueur a changé (32 puis 34
# caractères). Un nom enregistré d'au moins 31 caractères (32 moins une espace
# finale) est donc un nom tronqué : il vaut pour le nom plus long qui commence
# pareil. En dessous, un préfixe commun ne prouve rien (« ID LOGISTICS … »).
NOM_TRONQUE_MIN = 31


class FactorIllisible(ValueError):
    """Message destiné à l'utilisateur."""


def norm(s: Any) -> str:
    s = str(s or "").strip().lower()
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip()


def cle_libelle(libelle: str) -> str:
    """« Achat de Factures No 2050267 » → « achat de factures »."""
    s = norm(libelle)
    s = re.sub(r"\bno\b\s*\d+\b", "", s)
    s = re.sub(r"\bnum(ero)?\b\s*\d+\b", "", s)
    return re.sub(r"\s+", " ", s).strip()


def norm_code_vendeur(raw: Any) -> str:
    s = str(raw or "").strip()
    try:
        f = float(s.replace(",", "."))
        if abs(f - round(f)) < 1e-9:
            return str(int(round(f)))
    except ValueError:
        pass
    return s


def montant(x: Any) -> float:
    if x is None:
        return 0.0
    if isinstance(x, (int, float)):
        return float(x)
    s = re.sub(r"\s", "", str(x)).replace(",", ".")
    try:
        return float(s) if s else 0.0
    except ValueError:
        return 0.0


def _date(d: Any) -> str:
    if isinstance(d, datetime):
        return d.strftime("%Y-%m-%d")
    return str(d or "").strip().split(" ", 1)[0]


def _entete(s: Any) -> str:
    s = norm(s)
    for c in ("’", "‘", "\x92", "`"):
        s = s.replace(c, "'")
    return s


def _nom_acheteur(brut: str) -> str:
    return str(brut or "").split("/", 1)[0].strip()


def siret(complement: str) -> Optional[str]:
    """SIRET annoncé comme tel. Un bloc de 14 chiffres sans « Siret : » n'en
    est pas un : les références de règlement en ont 14 aussi."""
    m = re.search(r"siret\s*:\s*([\d\s]{9,20})", str(complement or ""), flags=re.IGNORECASE)
    chiffres = re.sub(r"\D", "", m.group(1)) if m else ""
    return chiffres[:14] if len(chiffres) >= 14 else None


def _est_siret(compte: str) -> bool:
    return bool(re.fullmatch(r"\d{14}", compte or ""))


def _compte_complet(compte: str) -> str:
    """519320 et 519320000000 désignent le même compte."""
    c = str(compte or "").strip()
    return c.ljust(12, "0") if c.isdigit() else c


def lire_lignes(table: List[List[Any]]) -> List[Dict[str, Any]]:
    """Lignes utiles d'un fichier factor (en-têtes cherchés dans les 40 premières)."""
    idx = None
    debut = 0
    manquantes: List[str] = list(COLONNES.values())
    for i, row in enumerate(table[:40]):
        entetes = {_entete(v): n for n, v in enumerate(row or []) if str(v or "").strip()}
        absentes = [c for c in COLONNES.values() if _entete(c) not in entetes]
        if not absentes:
            idx = {k: entetes[_entete(c)] for k, c in COLONNES.items()}
            debut = i + 1
            break
        if len(absentes) < len(manquantes):
            manquantes = absentes
    if idx is None:
        raise FactorIllisible("En-têtes Factor introuvables. Colonne(s) absente(s) : " + ", ".join(manquantes) + ".")
    lignes = []
    for row in table[debut:]:
        if not row or all(v in (None, "") for v in row):
            continue
        row = list(row) + [None] * (max(idx.values()) + 1 - len(row))
        d, c = montant(row[idx["debit"]]), montant(row[idx["credit"]])
        if d == 0.0 and c == 0.0:
            continue
        lignes.append({
            "code": norm_code_vendeur(row[idx["code"]]),
            "codif": str(row[idx["codif"]] or "").strip().upper(),
            "date": _date(row[idx["date"]]),
            "lib": str(row[idx["lib"]] or "").strip(),
            "debit": d,
            "credit": c,
            "acheteur": str(row[idx["acheteur"]] or "").strip(),
            "complement": str(row[idx["complement"]] or "").strip(),
        })
    return lignes


class Correspondances:
    """Comptes par relevé, par libellé et par acheteur."""

    def __init__(self, releves: List[dict], comptes: List[dict], acheteurs: List[dict]):
        self.releves = {
            (norm_code_vendeur(r["code_vendeur"]), str(r["codification"]).strip().upper()): r for r in releves
        }
        self.comptes = {r["libelle_key"]: str(r["numero_compte"] or "").strip() for r in comptes}
        self.sirets: Dict[Tuple[str, str], set] = {}
        self.acheteurs: Dict[Tuple[Optional[str], str], List[str]] = {}
        for r in acheteurs:
            cle = (norm_code_vendeur(r["code_vendeur"]) or None, norm(r["raison_sociale"]))
            compte = str(r["identifiant"] or "").strip()
            if cle[1] and compte:
                self.acheteurs.setdefault(cle, []).append(compte)

    def relever_sirets(self, lignes: List[dict]) -> None:
        """Le factor n'indique le SIRET que sur une partie des lignes d'un
        client : on le retient pour les autres, afin qu'un même client ne sorte
        pas tantôt sur son SIRET, tantôt sans compte."""
        for l in lignes:
            s = siret(l["complement"]) if l["acheteur"] else None
            if s:
                self.sirets.setdefault((l["code"], norm(_nom_acheteur(l["acheteur"]))), set()).add(s)

    def _comptes_acheteur(self, code: str, brut: str) -> Tuple[List[str], bool]:
        """(comptes, nom_rapproche). Le libellé complet « NOM/VILLE » passe
        avant le nom seul : il départage deux établissements du même nom."""
        for nom in (norm(brut), norm(_nom_acheteur(brut))):
            for cv in (code or None, None):
                if (cv, nom) in self.acheteurs:
                    return self.acheteurs[(cv, nom)], False
        nom = norm(_nom_acheteur(brut))
        proches = [
            c for (cv, n), c in self.acheteurs.items()
            if cv in (code or None, None) and len(n) >= NOM_TRONQUE_MIN and nom.startswith(n)
        ]
        return (proches[0], True) if len(proches) == 1 else ([], False)

    def acheteur(self, code: str, brut: str, complement: str) -> Tuple[str, Optional[str], List[str]]:
        """(compte, motif, comptes possibles). Motif : None, 'nom_rapproche',
        'doublon', 'siret' (avertissements) ou 'acheteur_inconnu' (bloquant)."""
        trouves, rapproche = self._comptes_acheteur(code, brut)
        vrais = [c for c in trouves if not _est_siret(c)]
        if len(vrais) > 1:
            return vrais[-1], "doublon", vrais
        if vrais:
            return vrais[0], ("nom_rapproche" if rapproche else None), vrais
        connus = self.sirets.get((code, norm(_nom_acheteur(brut))), set())
        compte = trouves[-1] if trouves else (
            siret(complement) or (next(iter(connus)) if len(connus) == 1 else None))
        return (compte, "siret", [compte]) if compte else ("", "acheteur_inconnu", [])

    def libelle(self, code: str, lib: str) -> str:
        """Compte d'un libellé. S'il s'agit du compte de centralisation d'un
        relevé (« Achat de factures » → 519320), on prend celui du même relevé
        pour CE code vendeur (519330 à l'export)."""
        compte = self.comptes.get(cle_libelle(lib), "")
        for (cv, codif), r in self.releves.items():
            if compte and cv != code and _compte_complet(r["numero_compte"]) == _compte_complet(compte):
                propre = self.releves.get((code, codif))
                return str(propre["numero_compte"]).strip() if propre else compte
        return compte


_BLOQUANTS = {"acheteur_inconnu", "compte_manquant"}


def _montant_cw(x: float) -> str:
    x = round(x, 2)
    return str(int(x)) if x == int(x) else ("%.2f" % x).rstrip("0")


def _miroir(l: dict, inverse: bool = False) -> tuple:
    d, c = round(l["debit"], 2), round(l["credit"], 2)
    return (l["code"], l["date"], l["lib"]) + ((c, d) if inverse else (d, c))


def _releve(fichier: str, code: str, codif: str, conf: dict, lignes: List[dict],
            corr: Correspondances) -> Tuple[dict, List[dict]]:
    """Écritures d'un relevé, et lignes sans effet (même compte des deux côtés)."""
    central = str(conf["numero_compte"]).strip()
    ecritures: List[dict] = []
    neutres: List[dict] = []
    points: Dict[tuple, dict] = {}
    for l in lignes:
        if l["acheteur"]:
            compte, motif, possibles = corr.acheteur(code, l["acheteur"], l["complement"])
            libelle = l["acheteur"]
            nom = l["acheteur"] if motif == "doublon" else _nom_acheteur(l["acheteur"])
        else:
            compte, possibles = corr.libelle(code, l["lib"]), []
            motif = None if compte else "compte_manquant"
            libelle = l["lib"]
            nom = re.sub(r"\s+No\s+\d+$", "", l["lib"], flags=re.IGNORECASE)
            if compte and _compte_complet(compte) == _compte_complet(central):
                neutres.append(l)
                continue
        if motif:
            p = points.setdefault((motif, norm(nom)), {
                "motif": motif, "nom": nom, "code_vendeur": code, "compte": compte,
                "comptes_possibles": possibles, "bloquant": motif in _BLOQUANTS, "nb": 0,
            })
            p["nb"] += 1
        base = {"date": l["date"], "code_vendeur": code, "libelle": libelle}
        ecritures.append({**base, "compte": compte, "debit": l["debit"], "credit": l["credit"], "problem": motif})
        ecritures.append({**base, "compte": central, "debit": l["credit"], "credit": l["debit"], "problem": None})
    cw = "\n".join(
        "\t".join([e["date"], e["code_vendeur"], e["compte"], e["libelle"],
                   _montant_cw(e["debit"]), _montant_cw(e["credit"])])
        for e in ecritures
    )
    gardees = ecritures[::2]
    return {
        "fichier": fichier,
        "code_vendeur": code,
        "codification": codif,
        "journal": conf["journal"],
        "compte": central,
        "libelle": conf["libelle"] or "",
        "nb_lignes": len(gardees),
        "total_debit": round(sum(e["debit"] for e in gardees), 2),
        "total_credit": round(sum(e["credit"] for e in gardees), 2),
        "bloque": any(p["bloquant"] for p in points.values()),
        "points": sorted(points.values(), key=lambda p: (not p["bloquant"], p["motif"], -p["nb"])),
        "rows": ecritures,
        "cw_text": cw,
    }, neutres


def transformer(fichiers: List[Tuple[str, List[List[Any]]]], corr: Correspondances) -> Dict[str, Any]:
    """`fichiers` : [(nom, table)]. Rend un résultat par relevé, et les lignes
    écartées avec leur motif — rien ne disparaît sans être affiché."""
    groupes: Dict[Tuple[int, str, str], List[dict]] = {}
    for n, (_nom, table) in enumerate(fichiers):
        lignes_fichier = lire_lignes(table)
        corr.relever_sirets(lignes_fichier)
        for l in lignes_fichier:
            groupes.setdefault((n, l["code"], l["codif"]), []).append(l)

    releves: List[dict] = []
    a_ecarter: List[Tuple[str, str, str, str, List[dict]]] = []
    passees: Counter = Counter()  # lignes réellement écrites, pour chercher les miroirs
    codes_connus = {cv for cv, _ in corr.releves}
    for (n, code, codif), lignes in groupes.items():
        nom = fichiers[n][0]
        conf = corr.releves.get((code, codif))
        if not conf:
            a_ecarter.append((nom, code, codif, "codification" if code in codes_connus else "vendeur_inconnu", lignes))
            continue
        res, neutres = _releve(nom, code, codif, conf, lignes, corr)
        releves.append(res)
        ids = {id(l) for l in neutres}
        passees.update(_miroir(l) for l in lignes if id(l) not in ids)
        if neutres:
            a_ecarter.append((nom, code, codif, "meme_compte", neutres))

    ecartees = []
    for nom, code, codif, motif, lignes in a_ecarter:
        sans = []
        for l in lignes:
            cle = _miroir(l, inverse=True)
            if passees[cle] > 0:
                passees[cle] -= 1
            else:
                sans.append(l)
        ecartees.append({
            "fichier": nom, "code_vendeur": code, "codification": codif, "motif": motif,
            "nb": len(lignes), "nb_sans_miroir": len(sans),
            "lignes": [{"date": l["date"], "libelle": l["lib"], "debit": l["debit"], "credit": l["credit"],
                        "sans_miroir": any(l is s for s in sans)} for l in lignes],
        })

    vus = Counter((r["code_vendeur"], r["codification"]) for r in releves)
    for r in releves:
        r["en_double"] = vus[(r["code_vendeur"], r["codification"])] > 1
    ordre = {k: i for i, k in enumerate(corr.releves)}
    releves.sort(key=lambda r: ordre[(r["code_vendeur"], r["codification"])])
    return {"success": True, "releves": releves, "ecartees": ecartees}
