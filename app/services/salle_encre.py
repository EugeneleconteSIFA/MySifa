"""Salle d'encre : étagères et inventaire des encres en pots.

Le stock encre de MySifa est recopié de RVGI (`encres_rvgi`), qui fait foi.
L'inventaire ne le modifie donc jamais : il garde le comptage à part, une
ligne par encre × emplacement (étagère + niveau), en pots, et le compare au
stock RVGI. À la clôture, le stock RVGI est figé encre par encre
(`encre_inventaire_cloture`) : l'écart reste celui du jour du comptage, même
quand RVGI bouge ensuite.

Une salle est désignée par le préfixe de son élément du plan (`salle_etageres.salle`).
"""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional

from datetime import date, timedelta

from config import ENCRE_INVENTAIRE_FREQUENCE_JOURS, ENCRE_KG_PAR_POT

CATEGORIE_ENCRE = "encre"
NIVEAUX_MAX = 12
# Un pot d'encre pèse quelques kilos, un fût 200 : au-delà, c'est une faute de frappe.
KG_PAR_POT_MAX = 1000.0
POTS_MAX = 10000.0
FREQUENCE_MAX = 366


class Refus(ValueError):
    """Erreur affichable telle quelle à l'utilisateur."""


def _maintenant() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def salle_valide(salle: str) -> str:
    s = (salle or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{1,10}", s):
        raise Refus("Salle inconnue.")
    return s


# ── Étagères ─────────────────────────────────────────────────────────

def etageres(conn: sqlite3.Connection, salle: str) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """SELECT id, code, rangee, rangee_ordre, position, niveaux
             FROM salle_etageres WHERE salle=? AND actif=1
            ORDER BY rangee_ordre, position, code""",
        (salle,),
    ).fetchall()
    return [dict(r) for r in rows]


def _nettoyer_etagere(d: dict) -> dict:
    code = re.sub(r"\s+", "", str(d.get("code") or "")).upper()[:8]
    if not code or not re.fullmatch(r"[A-Z0-9]+", code):
        raise Refus("Code d'étagère invalide — lettres et chiffres, ex. C2.")
    rangee = " ".join(str(d.get("rangee") or "").split())[:30]
    if not rangee:
        raise Refus("Rangée manquante — ex. Centre.")
    try:
        r_ordre = int(d.get("rangee_ordre") or 1)
        pos = int(d.get("position") or 1)
        niv = int(d.get("niveaux") or 4)
    except (TypeError, ValueError):
        raise Refus("Rangée, position et niveaux sont des nombres entiers.") from None
    if not 1 <= niv <= NIVEAUX_MAX:
        raise Refus(f"Niveaux : entre 1 et {NIVEAUX_MAX}.")
    if not (1 <= r_ordre <= 50 and 1 <= pos <= 50):
        raise Refus("Ordre de rangée et position : entre 1 et 50.")
    return {"code": code, "rangee": rangee, "rangee_ordre": r_ordre, "position": pos, "niveaux": niv}


def enregistrer_etagere(conn, salle: str, d: dict, auteur: str,
                        etagere_id: Optional[int] = None) -> int:
    e = _nettoyer_etagere(d)
    dup = conn.execute(
        "SELECT id, actif FROM salle_etageres WHERE salle=? AND code=?", (salle, e["code"])
    ).fetchone()
    if dup and dup["id"] != etagere_id:
        if dup["actif"] or etagere_id is not None:
            raise Refus(f"L'étagère {e['code']} existe déjà.")
        # Une étagère retirée revient avec son historique de comptage.
        etagere_id = dup["id"]
    if etagere_id is None:
        cur = conn.execute(
            """INSERT INTO salle_etageres (salle, code, rangee, rangee_ordre, position, niveaux,
                                           actif, updated_at, updated_by)
               VALUES (?,?,?,?,?,?,1,?,?)""",
            (salle, e["code"], e["rangee"], e["rangee_ordre"], e["position"], e["niveaux"],
             _maintenant(), auteur),
        )
        return int(cur.lastrowid)
    ancien = conn.execute(
        "SELECT niveaux FROM salle_etageres WHERE id=? AND salle=?", (etagere_id, salle)
    ).fetchone()
    if not ancien:
        raise Refus("Étagère introuvable.")
    if e["niveaux"] < int(ancien["niveaux"]):
        occupe = conn.execute(
            """SELECT COUNT(*) FROM encre_inventaire_lignes l
                 JOIN encre_inventaires i ON i.id=l.inventaire_id
                WHERE l.etagere_id=? AND l.niveau>? AND i.statut='en_cours'""",
            (etagere_id, e["niveaux"]),
        ).fetchone()[0]
        if occupe:
            raise Refus("Des encres sont comptées sur les niveaux à retirer — déplacez-les d'abord.")
    conn.execute(
        """UPDATE salle_etageres SET code=?, rangee=?, rangee_ordre=?, position=?, niveaux=?,
                  actif=1, updated_at=?, updated_by=? WHERE id=? AND salle=?""",
        (e["code"], e["rangee"], e["rangee_ordre"], e["position"], e["niveaux"],
         _maintenant(), auteur, etagere_id, salle),
    )
    return int(etagere_id)


def retirer_etagere(conn, salle: str, etagere_id: int, auteur: str) -> None:
    occupe = conn.execute(
        """SELECT COUNT(*) FROM encre_inventaire_lignes l
             JOIN encre_inventaires i ON i.id=l.inventaire_id
            WHERE l.etagere_id=? AND i.statut='en_cours'""",
        (etagere_id,),
    ).fetchone()[0]
    if occupe:
        raise Refus("Des encres sont comptées sur cette étagère — déplacez-les d'abord.")
    cur = conn.execute(
        "UPDATE salle_etageres SET actif=0, updated_at=?, updated_by=? WHERE id=? AND salle=?",
        (_maintenant(), auteur, etagere_id, salle),
    )
    if not cur.rowcount:
        raise Refus("Étagère introuvable.")


# ── Encres ───────────────────────────────────────────────────────────

def encres(conn) -> List[Dict[str, Any]]:
    """Encres actives avec leur stock RVGI (recopié dans mp_stock) et leur teinte."""
    rows = conn.execute(
        """SELECT m.id, m.reference, m.designation, m.contenance_kg,
                  COALESCE(s.quantite, 0) AS stock_rvgi
             FROM matieres_premieres m
             LEFT JOIN mp_stock s ON s.matiere_id = m.id
            WHERE m.categorie=? AND COALESCE(m.actif, 1)=1
            ORDER BY m.designation COLLATE NOCASE""",
        (CATEGORIE_ENCRE,),
    ).fetchall()
    try:
        from app.services import encres_couleurs
        palette = encres_couleurs.charger(conn)
    except Exception:
        palette, encres_couleurs = {}, None
    out = []
    for r in rows:
        d = dict(r)
        d["stock_rvgi"] = float(d["stock_rvgi"] or 0)
        hx = None
        if encres_couleurs is not None:
            try:
                hx = encres_couleurs.resoudre(d["designation"], palette)
            except Exception:
                hx = None
        d["hex"] = hx
        out.append(d)
    return out


# ── Inventaires ──────────────────────────────────────────────────────

def _inventaire(conn, inventaire_id: int) -> sqlite3.Row:
    r = conn.execute("SELECT * FROM encre_inventaires WHERE id=?", (inventaire_id,)).fetchone()
    if not r:
        raise Refus("Inventaire introuvable.")
    return r


def _en_cours(conn, inventaire_id: int) -> sqlite3.Row:
    r = _inventaire(conn, inventaire_id)
    if r["statut"] != "en_cours":
        raise Refus("Inventaire clos — il ne se modifie plus.")
    return r


def ouvrir(conn, salle: str, date_comptage: str, auteur: str) -> int:
    if conn.execute(
        "SELECT 1 FROM encre_inventaires WHERE salle=? AND statut='en_cours'", (salle,)
    ).fetchone():
        raise Refus("Un inventaire est déjà en cours dans cette salle.")
    d = (date_comptage or "").strip()[:10]
    try:
        datetime.strptime(d, "%Y-%m-%d")
    except ValueError:
        raise Refus("Date de comptage invalide.") from None
    if d > datetime.now().strftime("%Y-%m-%d"):
        raise Refus("Date de comptage dans le futur.")
    cur = conn.execute(
        """INSERT INTO encre_inventaires (salle, date_comptage, statut, ouvert_le, ouvert_par)
           VALUES (?,?, 'en_cours', ?, ?)""",
        (salle, d, _maintenant(), auteur),
    )
    return int(cur.lastrowid)


def _nombre(v, nom: str, maxi: float) -> float:
    try:
        f = float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        raise Refus(f"{nom} invalide.") from None
    if f < 0 or f > maxi:
        raise Refus(f"{nom} : entre 0 et {maxi:g}.")
    return round(f, 3)


def _valider_ligne(conn, salle: str, d: dict) -> dict:
    try:
        mid = int(d.get("matiere_id"))
    except (TypeError, ValueError):
        raise Refus("Encre manquante.") from None
    if not conn.execute(
        "SELECT 1 FROM matieres_premieres WHERE id=? AND categorie=?", (mid, CATEGORIE_ENCRE)
    ).fetchone():
        raise Refus("Encre inconnue.")
    try:
        eid = int(d.get("etagere_id"))
        niv = int(d.get("niveau"))
    except (TypeError, ValueError):
        raise Refus("Emplacement manquant — choisissez une étagère et un niveau.") from None
    et = conn.execute(
        "SELECT niveaux FROM salle_etageres WHERE id=? AND salle=? AND actif=1", (eid, salle)
    ).fetchone()
    if not et:
        raise Refus("Étagère inconnue.")
    if not 1 <= niv <= int(et["niveaux"]):
        raise Refus(f"Niveau invalide — entre 1 et {et['niveaux']}.")
    pots = _nombre(d.get("nb_pots"), "Nombre de pots", POTS_MAX)
    # Tous les pots pèsent le même poids (config) : l'écran ne saisit que des pots.
    brut = d.get("kg_par_pot")
    kg = _nombre(ENCRE_KG_PAR_POT if brut in (None, "") else brut, "Poids d'un pot (kg)", KG_PAR_POT_MAX)
    if pots <= 0:
        raise Refus("Nombre de pots : au moins 0,25. Un pot absent ne se saisit pas.")
    if kg <= 0:
        raise Refus("Poids d'un pot manquant — kilos d'encre dans un pot plein.")
    com = (str(d.get("commentaire") or "").strip())[:200] or None
    return {"matiere_id": mid, "etagere_id": eid, "niveau": niv,
            "nb_pots": pots, "kg_par_pot": kg, "commentaire": com}


def _retenir_contenance(conn, matiere_id: int, kg: float) -> None:
    conn.execute("UPDATE matieres_premieres SET contenance_kg=? WHERE id=?", (kg, matiere_id))


def ajouter_ligne(conn, inventaire_id: int, d: dict, auteur: str) -> int:
    inv = _en_cours(conn, inventaire_id)
    v = _valider_ligne(conn, inv["salle"], d)
    # Même encre, même emplacement, même pot : on cumule plutôt que d'empiler des lignes.
    meme = conn.execute(
        """SELECT id, nb_pots FROM encre_inventaire_lignes
            WHERE inventaire_id=? AND matiere_id=? AND etagere_id=? AND niveau=? AND kg_par_pot=?""",
        (inventaire_id, v["matiere_id"], v["etagere_id"], v["niveau"], v["kg_par_pot"]),
    ).fetchone()
    if meme and not v["commentaire"]:
        conn.execute(
            "UPDATE encre_inventaire_lignes SET nb_pots=?, saisi_le=?, saisi_par=? WHERE id=?",
            (round(float(meme["nb_pots"]) + v["nb_pots"], 3), _maintenant(), auteur, meme["id"]),
        )
        lid = int(meme["id"])
    else:
        cur = conn.execute(
            """INSERT INTO encre_inventaire_lignes
               (inventaire_id, matiere_id, etagere_id, niveau, nb_pots, kg_par_pot,
                commentaire, saisi_le, saisi_par)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (inventaire_id, v["matiere_id"], v["etagere_id"], v["niveau"], v["nb_pots"],
             v["kg_par_pot"], v["commentaire"], _maintenant(), auteur),
        )
        lid = int(cur.lastrowid)
    _retenir_contenance(conn, v["matiere_id"], v["kg_par_pot"])
    _oublier_vide(conn, inventaire_id, v["etagere_id"], v["niveau"])
    return lid


def modifier_ligne(conn, inventaire_id: int, ligne_id: int, d: dict, auteur: str) -> None:
    inv = _en_cours(conn, inventaire_id)
    v = _valider_ligne(conn, inv["salle"], d)
    cur = conn.execute(
        """UPDATE encre_inventaire_lignes SET matiere_id=?, etagere_id=?, niveau=?, nb_pots=?,
                  kg_par_pot=?, commentaire=?, saisi_le=?, saisi_par=?
            WHERE id=? AND inventaire_id=?""",
        (v["matiere_id"], v["etagere_id"], v["niveau"], v["nb_pots"], v["kg_par_pot"],
         v["commentaire"], _maintenant(), auteur, ligne_id, inventaire_id),
    )
    if not cur.rowcount:
        raise Refus("Ligne introuvable.")
    _retenir_contenance(conn, v["matiere_id"], v["kg_par_pot"])
    _oublier_vide(conn, inventaire_id, v["etagere_id"], v["niveau"])


def supprimer_ligne(conn, inventaire_id: int, ligne_id: int) -> None:
    _en_cours(conn, inventaire_id)
    cur = conn.execute(
        "DELETE FROM encre_inventaire_lignes WHERE id=? AND inventaire_id=?",
        (ligne_id, inventaire_id),
    )
    if not cur.rowcount:
        raise Refus("Ligne introuvable.")


def _oublier_vide(conn, inventaire_id: int, etagere_id: int, niveau: int) -> None:
    # Des pots comptés ici : l'emplacement n'est plus « aucun pot ».
    conn.execute(
        "DELETE FROM encre_inventaire_vides WHERE inventaire_id=? AND etagere_id=? AND niveau=?",
        (inventaire_id, etagere_id, niveau),
    )


def marquer_vide(conn, inventaire_id: int, etagere_id: int, niveau, vide: bool, auteur: str) -> None:
    """Indique (ou retire) « aucun pot » sur un emplacement : vérifié, rien dessus."""
    inv = _en_cours(conn, inventaire_id)
    et = conn.execute(
        "SELECT niveaux FROM salle_etageres WHERE id=? AND salle=?", (etagere_id, inv["salle"])
    ).fetchone()
    if not et:
        raise Refus("Étagère introuvable dans cette salle.")
    try:
        niveau = int(niveau)
    except (TypeError, ValueError):
        raise Refus("Niveau invalide.") from None
    if not 1 <= niveau <= int(et["niveaux"]):
        raise Refus("Niveau hors de l'étagère.")
    if not vide:
        _oublier_vide(conn, inventaire_id, etagere_id, niveau)
        return
    if conn.execute(
        "SELECT 1 FROM encre_inventaire_lignes WHERE inventaire_id=? AND etagere_id=? AND niveau=?",
        (inventaire_id, etagere_id, niveau),
    ).fetchone():
        raise Refus("Des pots sont comptés ici — supprimez-les d'abord.")
    conn.execute(
        """INSERT OR REPLACE INTO encre_inventaire_vides
           (inventaire_id, etagere_id, niveau, vu_le, vu_par) VALUES (?,?,?,?,?)""",
        (inventaire_id, etagere_id, niveau, _maintenant(), auteur),
    )


def vides(conn, inventaire_id: int) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT etagere_id, niveau, vu_le, vu_par FROM encre_inventaire_vides WHERE inventaire_id=?",
        (inventaire_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def lignes(conn, inventaire_id: int) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """SELECT l.id, l.matiere_id, l.etagere_id, l.niveau, l.nb_pots, l.kg_par_pot,
                  l.commentaire, l.saisi_le, l.saisi_par, e.code AS etagere
             FROM encre_inventaire_lignes l
             LEFT JOIN salle_etageres e ON e.id = l.etagere_id
            WHERE l.inventaire_id=?
            ORDER BY e.rangee_ordre, e.position, l.niveau DESC, l.id""",
        (inventaire_id,),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["kg"] = round(float(d["nb_pots"]) * float(d["kg_par_pot"]), 3)
        out.append(d)
    return out


def recapitulatif(conn, inventaire_id: int, liste_encres: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Une ligne par encre comptée OU présente dans RVGI : compté, stock RVGI, écart.

    Pour un inventaire clos, le stock RVGI est celui figé à la clôture.
    """
    inv = _inventaire(conn, inventaire_id)
    fige = {}
    if inv["statut"] == "clos":
        fige = {r["matiere_id"]: float(r["stock_rvgi_kg"]) for r in conn.execute(
            "SELECT matiere_id, stock_rvgi_kg FROM encre_inventaire_cloture WHERE inventaire_id=?",
            (inventaire_id,),
        ).fetchall()}
    par_encre: Dict[int, Dict[str, Any]] = {}
    for li in lignes(conn, inventaire_id):
        p = par_encre.setdefault(li["matiere_id"], {"kg": 0.0, "pots": 0.0, "emplacements": []})
        p["kg"] += li["kg"]
        p["pots"] += float(li["nb_pots"])
        emp = f"{li['etagere'] or '?'} niv. {li['niveau']}"
        if emp not in p["emplacements"]:
            p["emplacements"].append(emp)
    out = []
    for e in liste_encres:
        c = par_encre.get(e["id"])
        rvgi = fige.get(e["id"], e["stock_rvgi"]) if inv["statut"] == "clos" else e["stock_rvgi"]
        if not c and abs(rvgi) < 1e-9:
            continue
        compte = round(c["kg"], 3) if c else 0.0
        out.append({
            "matiere_id": e["id"], "reference": e["reference"], "designation": e["designation"],
            "hex": e.get("hex"),
            "compte_kg": compte, "pots": round(c["pots"], 3) if c else 0.0,
            "emplacements": c["emplacements"] if c else [],
            "stock_rvgi_kg": round(rvgi, 3), "ecart_kg": round(compte - rvgi, 3),
        })
    out.sort(key=lambda x: (-abs(x["ecart_kg"]), x["designation"].lower()))
    return out


def cloturer(conn, inventaire_id: int, auteur: str) -> Dict[str, Any]:
    _en_cours(conn, inventaire_id)
    if not conn.execute(
        "SELECT 1 FROM encre_inventaire_lignes WHERE inventaire_id=?", (inventaire_id,)
    ).fetchone():
        raise Refus("Aucune encre comptée — rien à clore.")
    rec = recapitulatif(conn, inventaire_id, encres(conn))
    conn.execute("DELETE FROM encre_inventaire_cloture WHERE inventaire_id=?", (inventaire_id,))
    for r in rec:
        conn.execute(
            """INSERT INTO encre_inventaire_cloture (inventaire_id, matiere_id, stock_rvgi_kg, compte_kg)
               VALUES (?,?,?,?)""",
            (inventaire_id, r["matiere_id"], r["stock_rvgi_kg"], r["compte_kg"]),
        )
    conn.execute(
        "UPDATE encre_inventaires SET statut='clos', clos_le=?, clos_par=? WHERE id=?",
        (_maintenant(), auteur, inventaire_id),
    )
    return {
        "encres": len(rec),
        "compte_kg": round(sum(r["compte_kg"] for r in rec), 3),
        "stock_rvgi_kg": round(sum(r["stock_rvgi_kg"] for r in rec), 3),
    }


def abandonner(conn, inventaire_id: int) -> None:
    _en_cours(conn, inventaire_id)
    conn.execute("DELETE FROM encre_inventaire_lignes WHERE inventaire_id=?", (inventaire_id,))
    conn.execute("DELETE FROM encre_inventaire_vides WHERE inventaire_id=?", (inventaire_id,))
    conn.execute("DELETE FROM encre_inventaires WHERE id=?", (inventaire_id,))


def historique(conn, salle: str) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """SELECT i.id, i.date_comptage, i.statut, i.ouvert_par, i.clos_le, i.clos_par,
                  (SELECT COUNT(DISTINCT matiere_id) FROM encre_inventaire_lignes WHERE inventaire_id=i.id) AS nb_encres,
                  (SELECT COALESCE(SUM(nb_pots*kg_par_pot),0) FROM encre_inventaire_lignes WHERE inventaire_id=i.id) AS compte_kg
             FROM encre_inventaires i WHERE i.salle=?
            ORDER BY i.date_comptage DESC, i.id DESC LIMIT 50""",
        (salle,),
    ).fetchall()
    return [dict(r) for r in rows]


# ── Fréquence d'inventaire ──────────────────────────────────────────

def frequence(conn, salle: str) -> int:
    r = conn.execute(
        "SELECT frequence_jours FROM salle_inventaire_reglages WHERE salle=?", (salle,)
    ).fetchone()
    return int(r["frequence_jours"]) if r else int(ENCRE_INVENTAIRE_FREQUENCE_JOURS)


def regler_frequence(conn, salle: str, jours, auteur: str) -> int:
    try:
        j = int(str(jours).strip())
    except (TypeError, ValueError):
        raise Refus("Fréquence invalide — un nombre de jours.") from None
    if not 1 <= j <= FREQUENCE_MAX:
        raise Refus(f"Fréquence : entre 1 et {FREQUENCE_MAX} jours.")
    conn.execute(
        """INSERT INTO salle_inventaire_reglages (salle, frequence_jours, maj_le, maj_par)
           VALUES (?,?,?,?)
           ON CONFLICT(salle) DO UPDATE SET frequence_jours=excluded.frequence_jours,
                                            maj_le=excluded.maj_le, maj_par=excluded.maj_par""",
        (salle, j, _maintenant(), auteur),
    )
    return j


def echeance(conn, salle: str, aujourdhui: Optional[date] = None) -> Dict[str, Any]:
    """Où en est la salle : dernier inventaire clos, prochaine date, à faire ou non."""
    freq = frequence(conn, salle)
    r = conn.execute(
        """SELECT MAX(substr(date_comptage,1,10)) AS d FROM encre_inventaires
            WHERE salle=? AND statut='clos'""",
        (salle,),
    ).fetchone()
    dernier = r["d"] if r and r["d"] else None
    prochain = None
    if dernier:
        try:
            prochain = (date.fromisoformat(dernier) + timedelta(days=freq)).isoformat()
        except ValueError:
            prochain = None
    jour = (aujourdhui or date.today()).isoformat()
    return {
        "frequence_jours": freq,
        "dernier_clos": dernier,
        "prochain": prochain,
        "a_faire": prochain is None or jour > prochain,
    }


def salles_inventoriees(conn) -> List[Dict[str, Any]]:
    """Les salles à étagères, avec leur échéance (menu de MyStock)."""
    rows = conn.execute(
        "SELECT DISTINCT salle FROM salle_etageres WHERE actif=1 ORDER BY salle"
    ).fetchall()
    out = []
    for r in rows:
        plan = conn.execute(
            "SELECT libelle FROM plan_site_elements WHERE type='salle' AND UPPER(prefixe)=? ORDER BY id LIMIT 1",
            (r["salle"],),
        ).fetchone()
        out.append({"salle": r["salle"], "libelle": plan["libelle"] if plan else r["salle"],
                    **echeance(conn, r["salle"])})
    return out


def etat_salle(conn, salle: str, inventaire_id: Optional[int] = None) -> Dict[str, Any]:
    """Tout ce que l'écran de la salle affiche, en un appel.

    `inventaire` : celui demandé, sinon celui en cours, sinon le dernier clos
    (c'est lui qui dit où se trouve chaque encre).
    """
    try:
        from app.services import encres_rvgi
        encres_rvgi.synchroniser(conn)
    except Exception:
        pass
    plan = conn.execute(
        "SELECT libelle FROM plan_site_elements WHERE type='salle' AND UPPER(prefixe)=? ORDER BY id LIMIT 1",
        (salle,),
    ).fetchone()
    liste = encres(conn)
    inv = None
    if inventaire_id:
        inv = conn.execute(
            "SELECT * FROM encre_inventaires WHERE id=? AND salle=?", (inventaire_id, salle)
        ).fetchone()
    if inv is None:
        inv = conn.execute(
            """SELECT * FROM encre_inventaires WHERE salle=?
                ORDER BY (statut='en_cours') DESC, date_comptage DESC, id DESC LIMIT 1""",
            (salle,),
        ).fetchone()
    en_cours = conn.execute(
        "SELECT id FROM encre_inventaires WHERE salle=? AND statut='en_cours'", (salle,)
    ).fetchone()
    out: Dict[str, Any] = {
        "salle": {"code": salle, "libelle": plan["libelle"] if plan else salle},
        "etageres": etageres(conn, salle),
        "encres": liste,
        "en_cours_id": int(en_cours["id"]) if en_cours else None,
        "kg_par_pot": ENCRE_KG_PAR_POT,
        "echeance": echeance(conn, salle),
        "historique": historique(conn, salle),
        "inventaire": None,
    }
    if inv is not None:
        out["inventaire"] = {
            "id": inv["id"], "date_comptage": inv["date_comptage"], "statut": inv["statut"],
            "ouvert_par": inv["ouvert_par"], "clos_le": inv["clos_le"], "clos_par": inv["clos_par"],
            "lignes": lignes(conn, inv["id"]),
            "vides": vides(conn, inv["id"]),
            "recap": recapitulatif(conn, inv["id"], liste),
        }
    return out
