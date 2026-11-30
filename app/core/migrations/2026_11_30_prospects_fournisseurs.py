"""
MyAO — prospection fournisseurs (section « Prospects » de /ao).

Trois tables :

* `prospect_domaines` — référentiel des domaines d'activité (complexe adhésif,
  machines, négoce…), avec la couleur du point sur la carte. Éditable depuis
  la section Prospects : rien n'est codé en dur côté page.
* `prospects` — une fiche par entité (une usine, une filiale, un bureau de
  vente). Les homonymies sont fréquentes (Soontomax Shanghai / Taishan, M E X
  Oman / Dubaï) : la clé d'unicité est donc (nom, pays), pas le nom seul.
  Les champs multiples (contacts, sources, catalogue…) sont en JSON.
  `fournisseur_id` garde le lien avec `fournisseurs_fsc` après « Passer en
  fournisseur ».
* `prospect_brouillons` — les fiches proposées par la recherche IA, en
  attente de validation. La recherche tourne en tâche de fond (une à deux
  minutes de recherche web) : le brouillon survit à un rechargement de page.

Seed : les 32 fiches issues des plaquettes de salon et de la recherche web du
27/11/2026 (résumé seulement — les fiches détaillées d'origine sont perdues ;
l'enrichissement passe par la recherche IA). `INSERT OR IGNORE` sur les clés
uniques : rejouable, et une fiche corrigée à la main n'est jamais écrasée.
"""

import json
from datetime import datetime

NOM = "prospects_fournisseurs"

_DOMAINES = [
    # (code, libellé, couleur du point sur la carte, ordre)
    ("complexe_adhesif", "Complexe adhésif", "#1D9E75", 10),
    ("machines", "Machines", "#7F77DD", 20),
    ("negoce", "Négoce", "#D85A30", 30),
    ("papier", "Papier", "#D4537E", 40),
    ("colle", "Colle", "#BA7517", 50),
    ("recyclage", "Recyclage", "#888780", 60),
]

_D = {"c": "complexe_adhesif", "m": "machines", "n": "negoce", "p": "papier", "a": "colle", "r": "recyclage"}
_C = {"h": "haute", "m": "moyenne", "b": "basse"}
# Pays affiché → (code ISO 3166-1 alpha-2, langue du premier contact).
_PAYS = {
    "France": ("FR", "fr"), "Inde": ("IN", "en"), "Chine": ("CN", "en"), "Égypte": ("EG", "en"),
    "Hong Kong": ("HK", "en"), "Espagne": ("ES", "es"), "Émirats": ("AE", "en"), "Oman": ("OM", "en"),
    "Turquie": ("TR", "en"), "Japon": ("JP", "en"), "Belgique": ("BE", "fr"), "Malaisie": ("MY", "en"),
    "Thaïlande": ("TH", "en"), "États-Unis": ("US", "en"),
}

_SEED = [
    ("Adestor France", "France", "Le Plessis-Robinson", "c", "h", 48.77, 2.24, "https://www.adestor.com", "", "Bureau commercial France-Benelux d'Adestor, ex-activité adhésifs de Lecta ; production en Espagne."),
    ("Chemline India", "Inde", "Delhi", "a", "m", 28.74, 77.12, "https://chemlineglobal.com", "info@chemlineglobal.com", "Adhésifs et revêtements depuis 1990, colles d'étiquetage. Homonymes possibles."),
    ("Hebei Fangda New Material", "Chine", "Yuanshi", "c", "m", 37.77, 114.53, "http://www.hbfd.cn", "", "Coté à Pékin. Colle hot melt et complexes, consommables logistique."),
    ("Gazelle", "Égypte", "Gizeh", "c", "h", 30.01, 31.21, "https://www.gazellelabel.com", "customercare@gazellenvelope.com", "Enveloppes depuis 2001, complexes adhésifs depuis 2023."),
    ("Guangdong Youhua", "Chine", "Dongguan", "c", "h", 23.09, 113.65, "https://www.youhualabel.com", "", "Matières autoadhésives et films enduits. ISO 9001/14001/45001, FSC."),
    ("Haining Baolilong (Boniron)", "Chine", "Haining", "c", "m", 30.4, 120.8, "https://www.eternitymaterials.com", "info@eternitymaterials.com", "Papiers et films autoadhésifs, marque Boniron."),
    ("Hongkong Jiuheng Printing", "Hong Kong", "Kwun Tong", "c", "h", 22.31, 114.22, "", "info@jh.com.hk", "Bureau de vente du groupe Jiuheng (Guangzhou). Site du groupe probablement piraté."),
    ("Jiangmen Hengyuan Label", "Chine", "Jiangmen", "c", "h", 22.57, 113.12, "https://www.hengyuanlabel.com", "hys@chinahypaper.com", "Bobines-mères et étiquettes finies (aussi concurrent)."),
    ("Lecta", "Espagne", "Barcelone", "p", "h", 41.4, 2.2, "https://www.lecta.com", "", "Groupe papetier : Torraspapel, Cartiere del Garda, Condat."),
    ("M E X Jebel Ali", "Émirats", "Dubaï", "n", "b", 25.01, 55.1, "https://mextrdng.com", "info@mextrdng.com", "Négoce de fournitures d'impression. Implantation non confirmée."),
    ("M E X Sohar", "Oman", "Sohar", "n", "b", 24.5, 56.62, "https://mextrdng.com", "info@mextrdng.com", "Négoce de fournitures d'impression. Implantation non confirmée."),
    ("Mitthanjee (MLJ Industries)", "Inde", "Noida", "c", "h", 28.54, 77.39, "https://www.mljind.com", "enquiry@mljindustries.com", "Groupe papier familial ; MLJ fabrique des complexes adhésifs."),
    ("Nandyavart", "Inde", "Chandigarh", "n", "h", 30.73, 76.78, "https://nandyavart.in", "info@nandyavart.in", "Négoce et export de papier, dont autoadhésif et thermique. FSC vérifié."),
    ("Reymak (Sthill)", "Turquie", "Manisa", "m", "m", 38.61, 27.43, "", "", "Arbres expansibles, à friction, porte-couteaux. Sites injoignables."),
    ("Riso France", "France", "Lyon", "m", "h", 45.76, 4.87, "https://www.risofrance.fr", "", "Filiale française de Riso Kagaku."),
    ("Riso Kagaku", "Japon", "Tokyo", "m", "h", 35.65, 139.75, "https://www.riso.co.jp/english/", "", "Duplicopieurs ; têtes jet d'encre industrielles via Riso Technologies."),
    ("RM Group", "Belgique", "Hoboken", "r", "h", 51.18, 4.35, "https://www.rm-group.be", "info@rmrg.be", "Recyclage de déchets de production papier et plastique."),
    ("Shanghai UPG", "Chine", "Shanghai", "m", "h", 31.27, 121.45, "https://www.upg-digital.com", "sales@upg-digital.com", "Machines d'impression et d'emballage, presses numériques étiquettes."),
    ("Shanghai Xinyouhua", "Chine", "Shanghai", "c", "h", 31.25, 121.22, "https://www.youhualabel.com", "", "Usine Est-Chine du groupe Youhua, créée en 2023."),
    ("Shenzhen Johnson", "Chine", "Shenzhen", "c", "h", 22.75, 113.93, "https://szjohnson.com", "sales@szjohnson.com", "Complexes adhésifs depuis 2013, origine supports thermiques."),
    ("Sinosea", "Chine", "Hangzhou", "p", "m", 30.27, 120.16, "", "", "Papiers couchés, cartons, papier support. Pas de site officiel."),
    ("Soontomax Taishan", "Chine", "Taishan", "c", "h", 22.35, 112.88, "https://www.soontomax.com", "Mandy@soontomax.com.cn", "Fabricant intégré de complexes adhésifs depuis 1994."),
    ("Soontomax Shanghai", "Chine", "Shanghai", "c", "b", 31.23, 121.47, "https://www.soontomax.com", "", "Entité incertaine : vérifier l'adresse sur la plaquette."),
    ("Suzhou Fuzhou", "Chine", "Taicang", "c", "h", 31.53, 121.03, "http://www.fzlabel.com", "", "Usine Est-Chine du groupe Fuzhou."),
    ("Thai KK Malaysia", "Malaisie", "Ulu Tiram", "c", "m", 1.6, 103.82, "https://thaikk.com.my", "", "Filiale malaisienne de Thai KK, produits inconnus."),
    ("Thai KK Industry", "Thaïlande", "Bang Sao Thong", "c", "h", 13.58, 100.81, "https://thaikk.co.th", "e-commerce@thaikk.co.th", "Complexes adhésifs, étiquettes autocollantes et rubans."),
    ("Tianjin Fuzhou", "Chine", "Tianjin", "c", "m", 39.13, 117.2, "http://www.fzlabel.com", "", "Usine Nord-Chine du groupe Fuzhou."),
    ("Ultra", "Turquie", "Ankara", "m", "h", 39.96, 32.57, "https://www.ultrainc.com.tr", "ultra@ultrainc.com.tr", "Presses offset UV, marquage jet d'encre, RFID."),
    ("Valco Melton Espagne", "Espagne", "Orkoien", "m", "h", 42.82, -1.7, "https://www.valcomelton.com", "", "Siège européen et usine. Dépose de colle, contrôle qualité."),
    ("Valco Melton France", "France", "Fleurieu-sur-Saône", "m", "h", 45.86, 4.85, "https://fr.valcomelton.com", "france@valcomelton.com", "Filiale commerciale et service, près de Lyon."),
    ("Valco Melton", "États-Unis", "Cincinnati", "m", "h", 39.29, -84.46, "https://www.valcomelton.com", "", "Systèmes de dépose d'adhésifs et de vision. Groupe Graco depuis 2026."),
    ("Zhongshan Fuzhou", "Chine", "Zhongshan", "c", "h", 22.55, 113.48, "http://www.fzlabel.com", "", "Tête du groupe Fuzhou : bobines-mères, enduction, refente."),
]


def appliquer(conn):
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS prospect_domaines (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL UNIQUE,
            libelle TEXT NOT NULL,
            couleur TEXT NOT NULL DEFAULT '#888780',
            ordre INTEGER NOT NULL DEFAULT 100,
            actif INTEGER NOT NULL DEFAULT 1,
            created_at TEXT,
            updated_at TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS prospects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL,
            groupe TEXT,
            entites_liees TEXT,          -- JSON : liste de noms
            pays TEXT,
            code_pays TEXT,              -- ISO 3166-1 alpha-2
            ville TEXT,
            adresse TEXT,
            lat REAL,
            lon REAL,
            site_web TEXT,
            domaine_code TEXT,           -- prospect_domaines.code
            activite TEXT,
            catalogue TEXT,              -- JSON : liste de produits
            certifications TEXT,         -- JSON : liste
            salons TEXT,                 -- JSON : liste
            contacts TEXT,               -- JSON : {emails:[], telephones:[], linkedin:[], personnes:[{nom, fonction, email}]}
            pertinence_sifa TEXT,
            confiance TEXT NOT NULL DEFAULT 'moyenne',
            incertitudes TEXT,
            sources TEXT,                -- JSON : [{url, titre}]
            langue TEXT NOT NULL DEFAULT 'en',
            statut TEXT NOT NULL DEFAULT 'a_contacter',
            notes TEXT,
            origine TEXT NOT NULL DEFAULT 'manuel',
            fournisseur_id INTEGER,
            contacte_le TEXT,
            created_at TEXT,
            updated_at TEXT,
            created_by TEXT,
            UNIQUE (nom, pays)
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_prospects_domaine ON prospects(domaine_code)")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS prospect_brouillons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            requete TEXT NOT NULL,
            prospect_id INTEGER,         -- enrichissement d'une fiche existante
            statut TEXT NOT NULL DEFAULT 'en_cours',   -- en_cours, pret, erreur, valide, abandonne
            fiche TEXT,                  -- JSON proposé par l'IA
            erreur TEXT,
            created_by TEXT,
            created_by_id INTEGER,
            created_at TEXT,
            updated_at TEXT
        )
        """
    )

    maintenant = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    for code, libelle, couleur, ordre in _DOMAINES:
        conn.execute(
            "INSERT OR IGNORE INTO prospect_domaines (code, libelle, couleur, ordre, actif, created_at, updated_at) "
            "VALUES (?,?,?,?,1,?,?)",
            (code, libelle, couleur, ordre, maintenant, maintenant),
        )

    n = 0
    for nom, pays, ville, d, c, lat, lon, site, email, resume in _SEED:
        code_pays, langue = _PAYS.get(pays, ("", "en"))
        contacts = json.dumps({"emails": [email] if email else [], "telephones": [], "linkedin": [], "personnes": []},
                              ensure_ascii=False)
        cur = conn.execute(
            """INSERT OR IGNORE INTO prospects
               (nom, pays, code_pays, ville, lat, lon, site_web, domaine_code, activite, contacts,
                confiance, sources, langue, statut, origine, created_at, updated_at, created_by)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,'a_contacter','salon',?,?,'Reprise salon 27/11/2026')""",
            (nom, pays, code_pays, ville, lat, lon, site or None, _D[d], resume, contacts,
             _C[c], "[]", langue, maintenant, maintenant),
        )
        n += cur.rowcount or 0
    conn.commit()
    print(f"[MySifa] migration {NOM} : {n} prospect(s) repris.")
