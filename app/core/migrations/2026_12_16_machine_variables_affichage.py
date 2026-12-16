"""
Vue en direct des machines : ce qui s'affiche, dans quel ordre, et en français.

Ajoute à `machine_variables` (référentiel créé par `machine_signaux_referentiel`) :

- `afficher`  : la variable est une tuile de la vue en direct (0/1) ;
- `ordre`     : place de la tuile ;
- `decimales` : arrondi d'affichage (NULL = automatique) ;
- `cible_variable_id` : variable qui donne l'objectif de celle-ci (barre de
  progression : « 2 111 / 2 500 étiquettes »).

Seed : libellés français, unités, rôles et tuiles de l'enrouleur à tourelle de
la Cohésio 2 (programme automate 22769_Turret_rev3), relevés le 16/12/2026 sur
l'automate. Les noms d'origine sont en anglais technique (« bGuardOpened
TurretKnifeAreaAlm ») : sans libellé, la vue en direct serait illisible.

Garde-fou : une variable n'est complétée que si son libellé est encore vide.
Ce qui a été qualifié dans Paramètres n'est jamais réécrit. Les variables
absentes sont créées (le collecteur les aurait créées au premier envoi, sans
libellé), ce qui rend le seed utile aussi sur une base neuve.
"""

NOM = "machine_variables_affichage"
DEPEND = ["machine_signaux_referentiel"]

ADRESSE = "opc.tcp://192.168.100.55:4840"
CODE_MACHINE = "C2"

# (nom automate, libellé, unité, rôle, afficher, ordre, décimales, cible)
_TUILES = [
    ("iActualPressSpeed_mmi", "Vitesse", "m/min", "vitesse", 1, 10, 0, None),
    ("rCurrentProductOrLenghtCount_mmi", "Rouleau en cours", "étiq.", "compteur", 1, 20, 0,
     "iProductOrLengthCountDesired_mmi"),
    ("rCurrentRollDiameter_mmi", "Diamètre du rouleau", "cm", "mesure", 1, 30, 1, None),
    ("rActualFestoonTensionFeedback_mmi", "Tension", "kg", "mesure", 1, 40, 1, None),
    ("rTensionDesiredWithTaper_mmi", "Tension de consigne", "kg", "reglage", 1, 45, 1, None),
    ("iAutomaticCutsCount_mmi", "Coupes automatiques", "", "compteur", 1, 50, 0, None),
    ("rTotalLengthCount_mmi", "Compteur total", "m", "compteur", 1, 60, 0, None),
    ("iFestoonPosition_0_100_mmi", "Position du festonneur", "%", "mesure", 1, 70, 0, None),
    ("rFestoonPressurePSIDisplay_mmi", "Pression du festonneur", "psi", "mesure", 1, 80, 1, None),
]

# (nom automate, libellé, unité, rôle, décimales) — qualifiés, pas affichés en tuile
_AUTRES = [
    ("iFinalRewindRPMDisplay_mmi", "Rotation enroulement final", "tr/min", "mesure", 0),
    ("iEarlyRewindRPMDisplay_mmi", "Rotation pré-enroulement", "tr/min", "mesure", 0),
    ("iProductOrLengthCountDesired_mmi", "Étiquettes par rouleau", "étiq.", "reglage", 0),
    ("rLabelLength_mmi", "Longueur d'étiquette", "mm", "reglage", 1),
    ("rGapBetweenlabels_mmi", "Espace entre étiquettes", "mm", "reglage", 2),
    ("rMaterialThickness_mmi", "Épaisseur matière", "µm", "reglage", 0),
    ("rRewindingTensionSetpoint_mmi", "Consigne de tension", "kg", "reglage", 1),
    ("rCoreOutsideDiameter_mmi", "Diamètre extérieur du mandrin", "cm", "reglage", 1),
    ("rMaximumRollDiameter_inch_mmi", "Diamètre maximum du rouleau", "po", "reglage", 1),
    ("rTotalProductionCount_mmi", "Production totale", "", "compteur", 0),
    ("iTurretGeneralStatus_mmi", "État général de la tourelle", "", "etat", 0),
    ("bTurretIsIndexing_mmi", "Tourelle en indexage", "", "etat", None),
    ("bActiveAlarms_mmi", "Alarme active", "", "mesure", None),
    ("bActiveWarnings_mmi", "Avertissement actif", "", "mesure", None),
    ("iNumberOfActiveAlarms_mmi", "Nombre d'alarmes actives", "", "mesure", 0),
    ("iNumberOfActiveWarnings_mmi", "Nombre d'avertissements actifs", "", "mesure", 0),
    ("sProgramFileName", "Programme automate", "", "texte", None),
    ("sProgramDate", "Date du programme automate", "", "texte", None),
]

_ALARMES = {
    "b1stRewindDriveFaultAlm": "Défaut variateur 1er enroulement",
    "b1stRewindingBeltRetractionAlm": "Recul courroie 1er enroulement",
    "b2ndRewindDriveFaultAlm": "Défaut variateur 2e enroulement",
    "b2ndRewindingBeltRetractionAlm": "Recul courroie 2e enroulement",
    "bAtLeastOneActuatorTimedOutAlm": "Actionneur hors délai",
    "bBackingBarExtensionAlm": "Sortie barre d'appui",
    "bBackingBarRetractionAlm": "Rentrée barre d'appui",
    "bBackingBarRetractionNotOKAlm": "Barre d'appui non rentrée",
    "bBroomRetractionAlm": "Rentrée balai",
    "bBumperRetractionAlm": "Rentrée butoir",
    "bBumperRetractionNotOKAlm": "Butoir non rentré",
    "bCoreLoaderConveyorKiAlm": "Convoyeur du chargeur de mandrins (Ki)",
    "bCoreLoaderConveyorKoAlm": "Convoyeur du chargeur de mandrins (Ko)",
    "bCoreLoaderCoreChuckKiAlm": "Pince mandrin du chargeur (Ki)",
    "bCoreLoaderCoreChuckKoAlm": "Pince mandrin du chargeur (Ko)",
    "bCoreLoaderLeftDriveFaultAlm": "Défaut variateur chargeur gauche",
    "bCoreLoaderRightDriveFaultAlm": "Défaut variateur chargeur droit",
    "bCoreLoadingTimeOutAlm": "Chargement du mandrin trop long",
    "bCorePresentInFrontOfPusherTimeoutAlm": "Mandrin devant le poussoir trop longtemps",
    "bCoreStackPusherKoAlm": "Poussoir de la pile de mandrins (Ko)",
    "bCoreValuesInvalidAlm_mmi": "Valeurs mandrin invalides",
    "bEstopAlm": "Arrêt d'urgence",
    "bFestoonCarriageDownAlm": "Chariot du festonneur en butée basse",
    "bFestoonCarriageUpAlm": "Chariot du festonneur en butée haute",
    "bFestoonZoneSafetyCircuitAlm": "Circuit de sécurité zone festonneur",
    "bForgottenRollAlm": "Rouleau oublié",
    "bGapSensorWatchDogAlm": "Capteur d'espace entre étiquettes muet",
    "bGlueUnitElevatorDnNotOKAlm": "Élévateur de l'encolleuse non descendu",
    "bGluingUnitFaultByTempCtrlAlm": "Défaut encolleuse (régulation de température)",
    "bGluingUnitFaultByTempSwitchesAlm": "Défaut encolleuse (thermostats)",
    "bGluingUnitRetractionAlm": "Rentrée encolleuse",
    "bGuardOpenedFestoonFrontDoorAlm": "Porte avant du festonneur ouverte",
    "bGuardOpenedFestoonLeftDoorAlm": "Porte gauche du festonneur ouverte",
    "bGuardOpenedFestoonRightDoorAlm": "Porte droite du festonneur ouverte",
    "bGuardOpenedGluePotDoorAlm": "Porte du pot de colle ouverte",
    "bGuardOpenedMeeteringRollDoorAlm": "Porte du rouleau de comptage ouverte",
    "bGuardOpenedSlittingUnitDrawerAlm": "Tiroir de refendage ouvert",
    "bGuardOpenedTurretKnifeAreaAlm": "Protection zone couteau de la tourelle ouverte",
    "bGuardOpenedTurretLeftTopDoorAlm": "Porte haute gauche de la tourelle ouverte",
    "bGuardOpenedTurretRightTopDoorAlm": "Porte haute droite de la tourelle ouverte",
    "bIndexingDriveFaultAlm": "Défaut variateur d'indexage",
    "bIndexingProtecNotOKAlm": "Protection d'indexage non conforme",
    "bKnifeExtensionAlm": "Sortie couteau",
    "bKnifeRetractionAlm": "Rentrée couteau",
    "bKnifeRetractionNotOKAlm": "Couteau non rentré",
    "bLockingPinRetractionAlm": "Rentrée goupille de verrouillage",
    "bMeeteringRollWatchDogAlm": "Rouleau de comptage muet",
    "bMobileSupportArmClampClosingAlm": "Fermeture pince du bras mobile",
    "bMobileSupportArmClampNotOpenedAlm": "Pince du bras mobile non ouverte",
    "bMobileSupportArmClampOpeningAlm": "Ouverture pince du bras mobile",
    "bMobileSupportArmCylExtensionAlm": "Sortie vérin du bras mobile",
    "bMobileSupportArmCylRetractionAlm": "Rentrée vérin du bras mobile",
    "bMobileSupportArmPinEngagementAlm": "Engagement goupille du bras mobile",
    "bMobileSupportArmPinNotReleasedAlm": "Goupille du bras mobile non libérée",
    "bMobileSupportArmPinReleaseAlm": "Libération goupille du bras mobile",
    "bPneumaticPressNotOKAlm": "Pression pneumatique insuffisante",
    "bRollDetectionOn1inCoreAlm": "Rouleau détecté sur mandrin 1 pouce",
    "bRollDetectionOn3inCoreAlm": "Rouleau détecté sur mandrin 3 pouces",
    "bRollEjectForkRetractionNotOKAlm": "Fourche d'éjection non rentrée",
    "bRollEjectorForkExtensionAlm": "Sortie fourche d'éjection",
    "bRollEjectorForkRetractionAlm": "Rentrée fourche d'éjection",
    "bRollEjectorPullerNotOKAlm": "Tireur d'éjection non conforme",
    "bRollPusherExtensionAlm": "Sortie pousseur de rouleau",
    "bRollPusherRetractionAlm": "Rentrée pousseur de rouleau",
    "bSafetyGuardOpenedDoorAboveRollEjectAlm": "Porte au-dessus de l'éjection ouverte",
    "bSlittingDriveOrMotorAlm": "Défaut variateur ou moteur de refendage",
    "bStationarySupportArmClampClosingAlm": "Fermeture pince du bras fixe",
    "bStationarySupportArmClampNotOpenedAlm": "Pince du bras fixe non ouverte",
    "bStationarySupportArmClampOpeningAlm": "Ouverture pince du bras fixe",
    "bTailRewArmRetractionNotOKAlm": "Bras de fin d'enroulement non rentré",
    "bTailRewindingArmRetractionAlm": "Rentrée bras de fin d'enroulement",
    "bTurretHomingNotValidAlm": "Prise d'origine de la tourelle non valide",
    "bTurretZoneSafetyCircuitAlm": "Circuit de sécurité zone tourelle",
    "btCoreLoaderMissingInPusherTimeOutAlm": "Mandrin absent du poussoir (délai dépassé)",
    "btInvalidCoreValuesTimeElapsedAlm": "Valeurs mandrin invalides (délai dépassé)",
    "btTimeToFillCoreInStackElapsedAlm": "Pile de mandrins à remplir (délai dépassé)",
    "btTimeToRemoveFinishedRollElapsedAlm": "Rouleau fini à retirer (délai dépassé)",
}

_AVERTISSEMENTS = {
    "bCoreLoadingStillWaitingWarn": "Chargement du mandrin en attente",
    "bEnableTurretManualMovesWarn": "Mouvements manuels de la tourelle activés",
    "bFillingOfCoreStackReqWarn": "Remplir la pile de mandrins",
    "bForceChucksActiveWarn": "Forçage des mandrins actif",
    "bGluePositionNotOKWarn": "Position de la colle non conforme",
    "bGluingUnitNotReadyWarn": "Encolleuse pas prête",
    "bLightCurtainTransgressedWarn": "Barrière immatérielle franchie",
    "bMaximumDiameterReachedWarn": "Diamètre maximum atteint",
    "bOutputForcingActiveWarn": "Forçage de sorties actif",
    "bRemovalTimeElapsedOnEjectRollWarn": "Rouleau éjecté à retirer",
    "bSlittingUnitUnlockedWarn": "Unité de refendage déverrouillée",
}


def _type(nom):
    if nom.startswith("bt") or nom.startswith("b"):
        return "bool"
    if nom.startswith("i"):
        return "int"
    if nom.startswith("r"):
        return "real"
    if nom.startswith("s"):
        return "text"
    return None


def _colonnes(conn):
    return {r[1] for r in conn.execute("PRAGMA table_info(machine_variables)")}


def appliquer(conn):
    cols = _colonnes(conn)
    for nom, ddl in (
        ("afficher", "INTEGER NOT NULL DEFAULT 0"),
        ("ordre", "INTEGER NOT NULL DEFAULT 0"),
        ("decimales", "INTEGER"),
        ("cible_variable_id", "INTEGER REFERENCES machine_variables(id)"),
    ):
        if nom not in cols:
            conn.execute(f"ALTER TABLE machine_variables ADD COLUMN {nom} {ddl}")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_machine_variables_affichage "
        "ON machine_variables(source_id, afficher, ordre)"
    )

    src = conn.execute(
        "SELECT s.id FROM machine_sources s JOIN machines m ON m.id = s.machine_id "
        "WHERE m.code = ? AND s.adresse = ?",
        (CODE_MACHINE, ADRESSE),
    ).fetchone()
    if not src:
        conn.commit()
        print(f"[MySifa] migration {NOM} : colonnes ajoutées, aucune source {CODE_MACHINE} à qualifier.")
        return
    source_id = src[0]

    lignes = []   # (nom, libellé, unité, rôle, afficher, ordre, décimales)
    lignes += [(n, l, u, r, a, o, d) for n, l, u, r, a, o, d, _ in _TUILES]
    lignes += [(n, l, u, r, 0, 0, d) for n, l, u, r, d in _AUTRES]
    lignes += [(n, l, "", "alarme", 0, 0, None) for n, l in _ALARMES.items()]
    lignes += [(n, l, "", "avertissement", 0, 0, None) for n, l in _AVERTISSEMENTS.items()]

    qualifiees = 0
    for nom, libelle, unite, role, afficher, ordre, decimales in lignes:
        conn.execute(
            "INSERT OR IGNORE INTO machine_variables (source_id, nom, role, type_valeur) "
            "VALUES (?, ?, ?, ?)",
            (source_id, nom, role, _type(nom)),
        )
        cur = conn.execute(
            """UPDATE machine_variables
                  SET libelle = ?, unite = ?, role = ?, afficher = ?, ordre = ?, decimales = ?
                WHERE source_id = ? AND nom = ?
                  AND (libelle IS NULL OR TRIM(libelle) = '')""",
            (libelle, unite or None, role, afficher, ordre, decimales, source_id, nom),
        )
        qualifiees += cur.rowcount

    for nom, *_, cible in _TUILES:
        if cible:
            conn.execute(
                """UPDATE machine_variables
                      SET cible_variable_id = (SELECT id FROM machine_variables
                                                WHERE source_id = ? AND nom = ?)
                    WHERE source_id = ? AND nom = ? AND cible_variable_id IS NULL""",
                (source_id, cible, source_id, nom),
            )
    conn.commit()
    print(f"[MySifa] migration {NOM} : {qualifiees} variable(s) qualifiée(s) "
          f"sur {len(lignes)} prévues (source {source_id}).")
