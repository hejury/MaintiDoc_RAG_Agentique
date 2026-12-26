# Traductions à vérifier : dépannage, consignes de sécurité, voyants et alarmes

Traduction automatique par `Helsinki-NLP/opus-mt-en-fr` (local), faite une fois à l'indexation et gardée en cache. Dans l'application, le texte original du manuel est toujours affiché sous la traduction. Colonne « À vérifier » : traduction rejetée (terme du glossaire absent, ou nombres différents de l'original) ; l'application n'affiche alors que le texte du manuel. Les autres lignes restent à relire : le contrôle automatique ne juge pas le sens. Les consignes de sécurité ont été relues à la main (rag/traductions_relues.json) ; leur traduction relue remplace celle du modèle.

<!-- voyants : début (scripts/traductions_voyants.py) -->
## Voyants et alarmes des documents fictifs (traductions relues à la main)

Écrites à la main pour les documents fictifs (`scripts/traductions_voyants.py`), rangées dans
`rag/traductions_relues.json`. L'interface affiche toujours la ligne exacte du manuel, puis cette
traduction ; un texte sans traduction est affiché seulement en anglais. Pour corriger : modifier le
script (ou le fichier JSON), puis relancer le script. Les nombres et unités sont recopiés tels quels.

### Signification des voyants (tableau 4-1) (14)

| Manuel | Traduction | OK ? |
|---|---|---|
| Communication with the drive lost | Communication perdue avec le variateur |  |
| Discharge pressure above the set limit | Pression de refoulement au-dessus de la limite réglée |  |
| Dry-run warning: suction pressure too low | Alerte de marche à sec : pression d'aspiration trop basse |  |
| Fault: motor stopped, see alarm code on the display | Défaut : moteur arrêté, voir le code d'alarme sur l'afficheur |  |
| Fault: pump stopped, see alarm code on the display | Défaut : pompe arrêtée, voir le code d'alarme sur l'afficheur |  |
| Maintenance due: regreasing interval reached | Entretien à faire : intervalle de regraissage atteint |  |
| Mechanical seal leak detected by the leak sensor | Fuite de la garniture mécanique détectée par le capteur de fuite |  |
| Motor running normally | Moteur en marche normale |  |
| Phase imbalance above 5 % detected | Déséquilibre de phases supérieur à 5 % détecté |  |
| Pump running normally | Pompe en marche normale |  |
| Running in reduced-speed eco mode (normal) | Marche en mode éco à vitesse réduite (normal) |  |
| Service interval reached: inspect seal and bearings | Intervalle d'entretien atteint : inspecter la garniture et les roulements |  |
| Suction strainer clogged: differential pressure high | Crépine d'aspiration colmatée : pression différentielle élevée |  |
| Winding temperature above warning limit (not yet a trip) | Température du bobinage au-dessus du seuil d'alerte (pas encore de déclenchement) |  |

### Description des alarmes (tableau 4-2) (8)

| Manuel | Traduction | OK ? |
|---|---|---|
| Bearing temperature high | Température des roulements élevée |  |
| Discharge pressure too high | Pression de refoulement trop élevée |  |
| Dry running (no liquid at suction) | Marche à sec (pas de liquide à l'aspiration) |  |
| Insulation resistance below limit | Résistance d'isolement sous la limite |  |
| Motor overload | Surcharge du moteur |  |
| Seal leak detected | Fuite de garniture détectée |  |
| Vibration above limit | Vibrations au-dessus de la limite |  |
| Winding temperature high (PTC sensor) | Température du bobinage élevée (sonde CTP) |  |

### Action des alarmes (tableau 4-2) (20)

| Manuel | Traduction | OK ? |
|---|---|---|
| Check alignment and fixing bolts; limit 2.8 mm/s RMS. | Vérifier l'alignement et les boulons de fixation ; limite 2.8 mm/s RMS. |  |
| Check alignment and fixing bolts; limit 3.5 mm/s RMS. | Vérifier l'alignement et les boulons de fixation ; limite 3.5 mm/s RMS. |  |
| Check alignment and fixing bolts; limit 4.5 mm/s RMS. | Vérifier l'alignement et les boulons de fixation ; limite 4.5 mm/s RMS. |  |
| Check alignment and fixing bolts; limit 7.1 mm/s RMS. | Vérifier l'alignement et les boulons de fixation ; limite 7.1 mm/s RMS. |  |
| Check discharge valve; maximum operating pressure 10 bar. | Vérifier la vanne de refoulement ; pression de service maximale 10 bar. |  |
| Check discharge valve; maximum operating pressure 16 bar. | Vérifier la vanne de refoulement ; pression de service maximale 16 bar. |  |
| Check discharge valve; maximum operating pressure 25 bar. | Vérifier la vanne de refoulement ; pression de service maximale 25 bar. |  |
| Check impeller for clogging and the motor current. | Vérifier que la roue n'est pas obstruée et contrôler le courant du moteur. |  |
| Do not restart. Measure insulation; minimum 10 MOhm at 500 V DC. | Ne pas redémarrer. Mesurer l'isolement : minimum 10 MOhm sous 500 V continu. |  |
| Do not restart. Measure insulation; minimum 100 MOhm at 500 V DC. | Ne pas redémarrer. Mesurer l'isolement : minimum 100 MOhm sous 500 V continu. |  |
| Do not restart. Measure insulation; minimum 20 MOhm at 500 V DC. | Ne pas redémarrer. Mesurer l'isolement : minimum 20 MOhm sous 500 V continu. |  |
| Do not restart. Measure insulation; minimum 5 MOhm at 500 V DC. | Ne pas redémarrer. Mesurer l'isolement : minimum 5 MOhm sous 500 V continu. |  |
| Do not restart. Measure insulation; minimum 50 MOhm at 500 V DC. | Ne pas redémarrer. Mesurer l'isolement : minimum 50 MOhm sous 500 V continu. |  |
| Reduce load; check cooling air flow. The motor may restart after cooling below 100 °C. | Réduire la charge ; vérifier le débit d'air de refroidissement. Le moteur peut redémarrer après refroidissement sous 100 °C. |  |
| Reduce load; check cooling air flow. The motor may restart after cooling below 105 °C. | Réduire la charge ; vérifier le débit d'air de refroidissement. Le moteur peut redémarrer après refroidissement sous 105 °C. |  |
| Reduce load; check cooling air flow. The motor may restart after cooling below 110 °C. | Réduire la charge ; vérifier le débit d'air de refroidissement. Le moteur peut redémarrer après refroidissement sous 110 °C. |  |
| Reduce load; check cooling air flow. The motor may restart after cooling below 115 °C. | Réduire la charge ; vérifier le débit d'air de refroidissement. Le moteur peut redémarrer après refroidissement sous 115 °C. |  |
| Stop the motor; check grease quantity and bearing condition. | Arrêter le moteur ; vérifier la quantité de graisse et l'état des roulements. |  |
| Stop the pump and replace the mechanical seal. | Arrêter la pompe et remplacer la garniture mécanique. |  |
| Stop the pump; check suction valve and tank level, then prime. | Arrêter la pompe ; vérifier la vanne d'aspiration et le niveau du réservoir, puis amorcer. |  |

<!-- voyants : fin -->

## f00637, p. 30 : Pump runs, but no water delivered

| Texte du manuel | Traduction | À vérifier |
|---|---|---|
| Pump runs, but no water delivered | Pompes, mais pas d'eau livrée |  |
| Flow through pump completely or partially obstructed | Débit à travers la pompe complètement ou partiellement obstrué |  |
| Locate and remove obstruction. Refer to Repair Instructions for disassembly. | Localiser et supprimer l'obstruction. Consultez les instructions de réparation pour le démontage. |  |
| Pump not primed | Pompe non amorcée |  |
| Reprime. Inspect suction system for air leaks. | Réamorcer. Inspecter le système d'aspiration pour détecter les fuites d'air. |  |
| Pressure required by system at design flow rate exceeds pressure rating of pump | La pression requise par le système au débit prévu dépasse la pression nominale de la pompe |  |
| Compare pump pressure and flow rate against pump characteristic curve. Check for closed or partially closed valve in discharge piping system. | Comparer la pression et le débit de la pompe à la courbe caractéristique de la pompe. Vérifier si la vanne est fermée ou partiellement fermée dans le système de tuyauterie de refoulement. |  |
| Obstruction in suction piping | Obstruction dans les conduites d'aspiration |  |
| Locate and remove obstruction. | Localiser et supprimer l'obstruction. |  |
| ⚠ Sécurité p. 17 : Hazardous voltage. Can shock, burn, or cause death. Disconnect power to pump before servicing. Do not attempt any wiring changes without first disconnecting power to pump. | Tension dangereuse : risque de choc électrique, de brûlure ou de mort. Coupez l'alimentation électrique de la pompe avant toute intervention. N'effectuez aucune modification du câblage sans avoir d'abord coupé l'alimentation électrique de la pompe. | relue à la main ; proposée par le modèle : « Tension dangereuse. Peut choquer, brûler ou causer la mort. Débranchez l'alimentation pour pomper avant l'entretien. Ne tentez pas de changer de câblage sans avoir d'abord débranché la puissance de la pompe. » |

## f00637, p. 30 : Not enough water delivered

| Texte du manuel | Traduction | À vérifier |
|---|---|---|
| Not enough water delivered | Pas assez d'eau livrée |  |
| Low voltage at motor | Faible tension au moteur |  |
| Running voltage across each leg of motor must be ±10%of nominal voltage shown on nameplate. | La tension de course sur chaque jambe du moteur doit être de ±10% de la tension nominale indiquée sur la plaque signalétique. |  |
| Motor leads improperly grouped for voltage | Fils de moteur mal groupés pour la tension |  |
| Frequency variation | Variation de la fréquence |  |
| Check frequency of power system. Must be less than 5% variation from motor nameplate rating. | Vérifier la fréquence du système d'alimentation. Doit être inférieur à 5 % de variation par rapport à la cote de plaque signalétique moteur. |  |
| Flow through pump completely or partially obstructed | Débit à travers la pompe complètement ou partiellement obstrué |  |
| Locate and remove obstruction. Refer to Repair Instructions for disassembly. | Localiser et supprimer l'obstruction. Consultez les instructions de réparation pour le démontage. |  |
| Wrong direction of rotation | Mauvaise direction de rotation |  |
| See manufacturer's Instructionsforreversing single phase motor. | Voir les instructions du fabricant concernant le moteur monophasé. |  |
| Internal leakage | Fuite interne |  |
| Pressure required by system at design flow rate exceeds pressure rating of pump | La pression requise par le système au débit prévu dépasse la pression nominale de la pompe |  |
| Compare pump pressure and flow rate against pump characteristic curve. Check for closed or partially closed valve in discharge piping system. | Comparer la pression et le débit de la pompe à la courbe caractéristique de la pompe. Vérifier si la vanne est fermée ou partiellement fermée dans le système de tuyauterie de refoulement. |  |
| Obstruction in suction piping | Obstruction dans les conduites d'aspiration |  |
| Locate and remove obstruction. | Localiser et supprimer l'obstruction. |  |

## f00637, p. 30 : Not enough pressure

| Texte du manuel | Traduction | À vérifier |
|---|---|---|
| Not enough pressure | Pas assez de pression |  |
| Low voltage at motor | Faible tension au moteur |  |
| Running voltage across each leg of motor must be ±10%of nominal voltage shown on nameplate. | La tension de course sur chaque jambe du moteur doit être de ±10% de la tension nominale indiquée sur la plaque signalétique. |  |
| Motor leads improperly grouped for voltage | Fils de moteur mal groupés pour la tension |  |
| Frequency variation | Variation de la fréquence |  |
| Check frequency of power system. Must be less than 5% variation from motor nameplate rating. | Vérifier la fréquence du système d'alimentation. Doit être inférieur à 5 % de variation par rapport à la cote de plaque signalétique moteur. |  |
| Flow through pump completely or partially obstructed | Débit à travers la pompe complètement ou partiellement obstrué |  |
| Locate and remove obstruction. Refer to Repair Instructions for disassembly. | Localiser et supprimer l'obstruction. Consultez les instructions de réparation pour le démontage. |  |
| Wrong direction of rotation | Mauvaise direction de rotation |  |
| See manufacturer's Instructionsforreversing single phase motor. | Voir les instructions du fabricant concernant le moteur monophasé. |  |
| Internal leakage | Fuite interne |  |
| Pressure required by system at design flow rate exceeds pressure rating of pump | La pression requise par le système au débit prévu dépasse la pression nominale de la pompe |  |
| Compare pump pressure and flow rate against pump characteristic curve. Check for closed or partially closed valve in discharge piping system. | Comparer la pression et le débit de la pompe à la courbe caractéristique de la pompe. Vérifier si la vanne est fermée ou partiellement fermée dans le système de tuyauterie de refoulement. |  |
| Obstruction in suction piping | Obstruction dans les conduites d'aspiration |  |
| Locate and remove obstruction. | Localiser et supprimer l'obstruction. |  |

## f00637, p. 30 : Excessive vibration

| Texte du manuel | Traduction | À vérifier |
|---|---|---|
| Excessive vibration | Vibrations excessives |  |
| Frequency variation | Variation de la fréquence |  |
| Check frequency of power system. Must be less than 5% variation from motor nameplate rating. | Vérifier la fréquence du système d'alimentation. Doit être inférieur à 5 % de variation par rapport à la cote de plaque signalétique moteur. |  |
| Flow through pump completely or partially obstructed | Débit à travers la pompe complètement ou partiellement obstrué |  |
| Locate and remove obstruction. Refer to Repair Instructions for disassembly. | Localiser et supprimer l'obstruction. Consultez les instructions de réparation pour le démontage. |  |
| Wrong direction of rotation | Mauvaise direction de rotation |  |
| See manufacturer's Instructionsforreversing single phase motor. | Voir les instructions du fabricant concernant le moteur monophasé. |  |
| Loose parts | Pièces détachées |  |
| Inspect. Repair. | Inspecter. réparation. |  |
| Obstruction in suction piping | Obstruction dans les conduites d'aspiration |  |
| Locate and remove obstruction. | Localiser et supprimer l'obstruction. |  |
| Pressure rating of pump exceeds pressure requirement of system at design flow rate | La pression nominale de la pompe dépasse la pression prescrite par le système au débit prévu |  |
| Compare pump pressure and flow rate against pump characteristic curve. Inspect discharge piping system for breaks, leaks, openby-pass valves, etc. If necessary, reduce flow rate by partially closing discharge valve. | Comparer la pression et le débit de la pompe à la courbe caractéristique de la pompe. Inspecter le système de tuyauterie de refoulement pour les ruptures, les fuites, les vannes de passage à découvert, etc. Si nécessaire, réduire le débit en fermant partiellement la soupape de refoulement. |  |

## f00637, p. 30 : Abnormalnoise

| Texte du manuel | Traduction | À vérifier |
|---|---|---|
| Abnormalnoise | Anomalie |  |
| Flow through pump completely or partially obstructed | Débit à travers la pompe complètement ou partiellement obstrué |  |
| Locate and remove obstruction. Refer to Repair Instructions for disassembly. | Localiser et supprimer l'obstruction. Consultez les instructions de réparation pour le démontage. |  |
| Wrong direction of rotation | Mauvaise direction de rotation |  |
| See manufacturer's Instructionsforreversing single phase motor. | Voir les instructions du fabricant concernant le moteur monophasé. |  |
| Pump not primed | Pompe non amorcée |  |
| Reprime. Inspect suction system for air leaks. | Réamorcer. Inspecter le système d'aspiration pour détecter les fuites d'air. |  |
| Loose parts | Pièces détachées |  |
| Inspect. Repair. | Inspecter. réparation. |  |
| Stuffing box not properly adjusted | presse-étoupe mal ajustée |  |
| Adjust gland. | Régler la presse-étoupe. |  |
| Obstruction in suction piping | Obstruction dans les conduites d'aspiration |  |
| Locate and remove obstruction. | Localiser et supprimer l'obstruction. |  |
| Pressure rating of pump exceeds pressure requirement of system at design flow rate | La pression nominale de la pompe dépasse la pression prescrite par le système au débit prévu |  |
| Compare pump pressure and flow rate against pump characteristic curve. Inspect discharge piping system for breaks, leaks, openby-pass valves, etc. If necessary, reduce flow rate by partially closing discharge valve. | Comparer la pression et le débit de la pompe à la courbe caractéristique de la pompe. Inspecter le système de tuyauterie de refoulement pour les ruptures, les fuites, les vannes de passage à découvert, etc. Si nécessaire, réduire le débit en fermant partiellement la soupape de refoulement. |  |

## f00637, p. 30 : Pump stops

| Texte du manuel | Traduction | À vérifier |
|---|---|---|
| Pump stops | Arrêts de la pompe |  |
| No voltage on one phase (Three Phase Units) | Pas de tension sur une seule phase (trois unités de phase) |  |
| Check phase voltage on line sideofstarter contactor. Isolate open circuit (circuit breaker, fuse, broken connections, etc.) | Vérifiez la tension de phase sur le contacteur côté ligne du démarreur. Circuit ouvert isolé (disjoncteur, fusible, connexions brisées, etc.) |  |
| Low voltage at motor | Faible tension au moteur |  |
| Running voltage across each leg of motor must be ±10%of nominal voltage shown on nameplate. | La tension de course sur chaque jambe du moteur doit être de ±10% de la tension nominale indiquée sur la plaque signalétique. |  |
| Motor leads improperly grouped for voltage | Fils de moteur mal groupés pour la tension |  |
| Thermal overload switch open | Interrupteur de surcharge thermique ouvert |  |
| Check phase-to-phase online side of starter contactor. | Vérifiez le côté en ligne phase-à-phase du contacteur démarreur. |  |
| Installation failure | Défaut d'installation |  |
| Check motor or windings to ground with megohmmeter. | Vérifiez le moteur ou les enroulements au sol avec le mégohmmètre. |  |
| Open windings | Enroulements ouverts |  |
| Check leg-to-leg with ohmmeter. | Vérifie la jambe à la jambe avec l'ohmmètre. |  |

## f00637, p. 30 : Overheating

| Texte du manuel | Traduction | À vérifier |
|---|---|---|
| Overheating | Surchauffe |  |
| No voltage on one phase (Three Phase Units) | Pas de tension sur une seule phase (trois unités de phase) |  |
| Check phase voltage on line sideofstarter contactor. Isolate open circuit (circuit breaker, fuse, broken connections, etc.) | Vérifiez la tension de phase sur le contacteur côté ligne du démarreur. Circuit ouvert isolé (disjoncteur, fusible, connexions brisées, etc.) |  |
| Low voltage at motor | Faible tension au moteur |  |
| Running voltage across each leg of motor must be ±10%of nominal voltage shown on nameplate. | La tension de course sur chaque jambe du moteur doit être de ±10% de la tension nominale indiquée sur la plaque signalétique. |  |
| Motor leads improperly grouped for voltage | Fils de moteur mal groupés pour la tension |  |
| Frequency variation | Variation de la fréquence |  |
| Check frequency of power system. Must be less than 5% variation from motor nameplate rating. | Vérifier la fréquence du système d'alimentation. Doit être inférieur à 5 % de variation par rapport à la cote de plaque signalétique moteur. |  |
| Wrong direction of rotation | Mauvaise direction de rotation |  |
| See manufacturer's Instructionsforreversing single phase motor. | Voir les instructions du fabricant concernant le moteur monophasé. |  |
| Internal leakage | Fuite interne |  |
| Loose parts | Pièces détachées |  |
| Inspect. Repair. | Inspecter. réparation. |  |
| Stuffing box not properly adjusted | presse-étoupe mal ajustée |  |
| Adjust gland. | Régler la presse-étoupe. |  |
| Pressure rating of pump exceeds pressure requirement of system at design flow rate | La pression nominale de la pompe dépasse la pression prescrite par le système au débit prévu |  |
| Compare pump pressure and flow rate against pump characteristic curve. Inspect discharge piping system for breaks, leaks, openby-pass valves, etc. If necessary, reduce flow rate by partially closing discharge valve. | Comparer la pression et le débit de la pompe à la courbe caractéristique de la pompe. Inspecter le système de tuyauterie de refoulement pour les ruptures, les fuites, les vannes de passage à découvert, etc. Si nécessaire, réduire le débit en fermant partiellement la soupape de refoulement. |  |

## f00637, p. 31 : Pump runs, but no water delivered

| Texte du manuel | Traduction | À vérifier |
|---|---|---|
| Pump runs, but no water delivered | Pompes, mais pas d'eau livrée |  |
| Pump not primed | Pompe non amorcée |  |
| Reprime. Inspect suction system for air leaks. | Réamorcer. Inspecter le système d'aspiration pour détecter les fuites d'air. |  |
| Pressure required by system at design flow rate exceeds pressure rating of pump | La pression requise par le système au débit prévu dépasse la pression nominale de la pompe |  |
| Compare pump pressure and flow rate against pump characteristic curve. Check for closed or partially closed valve in discharge piping system. | Comparer la pression et le débit de la pompe à la courbe caractéristique de la pompe. Vérifier si la vanne est fermée ou partiellement fermée dans le système de tuyauterie de refoulement. |  |
| Obstruction in suction piping | Obstruction dans les conduites d'aspiration |  |
| Locate and remove obstruction. | Localiser et supprimer l'obstruction. |  |

## f00637, p. 31 : Not enough water delivered

| Texte du manuel | Traduction | À vérifier |
|---|---|---|
| Not enough water delivered | Pas assez d'eau livrée |  |
| Speed too low | Vitesse trop basse |  |
| Refertoengine manufacturer'smanual. | Référez-vous au manuel du fabricant de moteurs. |  |
| Wrong direction of rotation | Mauvaise direction de rotation |  |
| Reverse rotation of three phase motor by interchanging any two leads. See manufacturer'sInstructionsforreversing single phase motor. | Rotation inverse du moteur à trois phases en échangeant deux fils. Voir les instructions du fabricant concernant le moteur monophasé. |  |
| Internal leakage | Fuite interne |  |
| Check impeller for wear of controlled clearances (See Repair Instructions). | Vérifiez le roue pour vérifier l'usure des dégagements contrôlés (voir Instructions de réparation). |  |
| Pressure required by system at design flow rate exceeds pressure rating of pump | La pression requise par le système au débit prévu dépasse la pression nominale de la pompe |  |
| Compare pump pressure and flow rate against pump characteristic curve. Check for closed or partially closed valve in discharge piping system. | Comparer la pression et le débit de la pompe à la courbe caractéristique de la pompe. Vérifier si la vanne est fermée ou partiellement fermée dans le système de tuyauterie de refoulement. |  |
| Obstruction in suction piping | Obstruction dans les conduites d'aspiration |  |
| Locate and remove obstruction. | Localiser et supprimer l'obstruction. |  |

## f00637, p. 31 : Not enough pressure

| Texte du manuel | Traduction | À vérifier |
|---|---|---|
| Not enough pressure | Pas assez de pression |  |
| Flow through pump completely or partially obstructed | Débit à travers la pompe complètement ou partiellement obstrué |  |
| Locate and remove obstruction. RefertoRepair Instructions for disassembly. | Localiser et supprimer l'obstruction. Référez-vous aux instructions de réparation pour le démontage. |  |
| Internal leakage | Fuite interne |  |
| Check impeller for wear of controlled clearances (See Repair Instructions). | Vérifiez le roue pour vérifier l'usure des dégagements contrôlés (voir Instructions de réparation). |  |
| Pressure required by system at design flow rate exceeds pressure rating of pump | La pression requise par le système au débit prévu dépasse la pression nominale de la pompe |  |
| Compare pump pressure and flow rate against pump characteristic curve. Check for closed or partially closed valve in discharge piping system. | Comparer la pression et le débit de la pompe à la courbe caractéristique de la pompe. Vérifier si la vanne est fermée ou partiellement fermée dans le système de tuyauterie de refoulement. |  |

## f00637, p. 31 : Excessive vibration

| Texte du manuel | Traduction | À vérifier |
|---|---|---|
| Excessive vibration | Vibrations excessives |  |
| Speed too high | Vitesse trop élevée |  |
| Refer to pump and engine power curves. Adjust. | Se référer aux courbes de puissance de la pompe et du moteur. Réglez. |  |
| Improper adjustment | Mauvais ajustement |  |
| Check fuel and ignition systems. Adjust per engine manufacturer's manual. | Vérifier le carburant et les systèmes d'allumage. Régler par le manuel du constructeur du moteur. |  |
| Flow through pump completely or partially obstructed | Débit à travers la pompe complètement ou partiellement obstrué |  |
| Locate and remove obstruction. RefertoRepair Instructions for disassembly. | Localiser et supprimer l'obstruction. Référez-vous aux instructions de réparation pour le démontage. |  |
| Wrong direction of rotation | Mauvaise direction de rotation |  |
| Reverse rotation of three phase motor by interchanging any two leads. See manufacturer'sInstructionsforreversing single phase motor. | Rotation inverse du moteur à trois phases en échangeant deux fils. Voir les instructions du fabricant concernant le moteur monophasé. |  |
| Pressure rating of pump exceeds pressure requirement of system at design flow rate | La pression nominale de la pompe dépasse la pression prescrite par le système au débit prévu |  |
| Compare pump pressure and flow rate against pump characteristic curve. Inspect discharge piping system for breaks, leaks, open by-pass valves, etc. Ifnecessary, reduce flow rate by partially closing discharge valve. | Comparer la pression et le débit de la pompe à la courbe caractéristique de la pompe. Inspecter le système de tuyauterie de refoulement pour les ruptures, les fuites, les vannes de dérivation ouvertes, etc. Si nécessaire, réduire le débit en fermant partiellement la soupape de refoulement. |  |

## f00637, p. 31 : Abnormal noise

| Texte du manuel | Traduction | À vérifier |
|---|---|---|
| Abnormal noise | Bruit anormal |  |
| Speed too high | Vitesse trop élevée |  |
| Refer to pump and engine power curves. Adjust. | Se référer aux courbes de puissance de la pompe et du moteur. Réglez. |  |
| Improper adjustment | Mauvais ajustement |  |
| Check fuel and ignition systems. Adjust per engine manufacturer's manual. | Vérifier le carburant et les systèmes d'allumage. Régler par le manuel du constructeur du moteur. |  |
| Flow through pump completely or partially obstructed | Débit à travers la pompe complètement ou partiellement obstrué |  |
| Locate and remove obstruction. RefertoRepair Instructions for disassembly. | Localiser et supprimer l'obstruction. Référez-vous aux instructions de réparation pour le démontage. |  |
| Wrong direction of rotation | Mauvaise direction de rotation |  |
| Reverse rotation of three phase motor by interchanging any two leads. See manufacturer'sInstructionsforreversing single phase motor. | Rotation inverse du moteur à trois phases en échangeant deux fils. Voir les instructions du fabricant concernant le moteur monophasé. |  |
| Pump not primed | Pompe non amorcée |  |
| Reprime. Inspect suction system for air leaks. | Réamorcer. Inspecter le système d'aspiration pour détecter les fuites d'air. |  |
| Loose parts | Pièces détachées |  |
| Inspect. Repair. | Inspecter. réparation. |  |
| Obstruction in suction piping | Obstruction dans les conduites d'aspiration |  |
| Locate and remove obstruction. | Localiser et supprimer l'obstruction. |  |
| Pressure rating of pump exceeds pressure requirement of system at design flow rate | La pression nominale de la pompe dépasse la pression prescrite par le système au débit prévu |  |
| Compare pump pressure and flow rate against pump characteristic curve. Inspect discharge piping system for breaks, leaks, open by-pass valves, etc. Ifnecessary, reduce flow rate by partially closing discharge valve. | Comparer la pression et le débit de la pompe à la courbe caractéristique de la pompe. Inspecter le système de tuyauterie de refoulement pour les ruptures, les fuites, les vannes de dérivation ouvertes, etc. Si nécessaire, réduire le débit en fermant partiellement la soupape de refoulement. |  |

## f00637, p. 31 : Pump stops

| Texte du manuel | Traduction | À vérifier |
|---|---|---|
| Pump stops | Arrêts de la pompe |  |
| Improper adjustment | Mauvais ajustement |  |
| Check fuel and ignition systems. Adjust per engine manufacturer's manual. | Vérifier le carburant et les systèmes d'allumage. Régler par le manuel du constructeur du moteur. |  |
| Fuel supply | Alimentation en carburant |  |
| Check fuel supply, fuel pump, filters, etc. | Vérifiez l'alimentation en carburant, pompe à carburant, filtres, etc. |  |

## f00637, p. 31 : Overheating

| Texte du manuel | Traduction | À vérifier |
|---|---|---|
| Overheating | Surchauffe |  |
| Rotating and/or reciprocating parts drag | Les parties rotatives et/ou réciproques sont traînées |  |
| Refer to engine manufacturer's manual. | Voir le manuel du constructeur du moteur. |  |
| Speed too high | Vitesse trop élevée |  |
| Refer to pump and engine power curves. Adjust. | Se référer aux courbes de puissance de la pompe et du moteur. Réglez. |  |
| Improper adjustment | Mauvais ajustement |  |
| Check fuel and ignition systems. Adjust per engine manufacturer's manual. | Vérifier le carburant et les systèmes d'allumage. Régler par le manuel du constructeur du moteur. |  |
| Wrong direction of rotation | Mauvaise direction de rotation |  |
| Reverse rotation of three phase motor by interchanging any two leads. See manufacturer'sInstructionsforreversing single phase motor. | Rotation inverse du moteur à trois phases en échangeant deux fils. Voir les instructions du fabricant concernant le moteur monophasé. |  |
| Internal leakage | Fuite interne |  |
| Check impeller for wear of controlled clearances (See Repair Instructions). | Vérifiez le roue pour vérifier l'usure des dégagements contrôlés (voir Instructions de réparation). |  |
| Loose parts | Pièces détachées |  |
| Inspect. Repair. | Inspecter. réparation. |  |
| Stuffing boxnot properly adjusted | Boîte de farce mal ajustée |  |
| Adjust gland. | Régler la presse-étoupe. |  |
| Pressure rating of pump exceeds pressure requirement of system at design flow rate | La pression nominale de la pompe dépasse la pression prescrite par le système au débit prévu |  |
| Compare pump pressure and flow rate against pump characteristic curve. Inspect discharge piping system for breaks, leaks, open by-pass valves, etc. Ifnecessary, reduce flow rate by partially closing discharge valve. | Comparer la pression et le débit de la pompe à la courbe caractéristique de la pompe. Inspecter le système de tuyauterie de refoulement pour les ruptures, les fuites, les vannes de dérivation ouvertes, etc. Si nécessaire, réduire le débit en fermant partiellement la soupape de refoulement. |  |

## MN403, p. 14 : Motor will not start

| Texte du manuel | Traduction | À vérifier |
|---|---|---|
| Motor will not start | Le moteur ne démarre pas |  |
| Usually caused by line trouble, such as, single phasing at the starter. | Habituellement causé par des problèmes de ligne, comme, marche en monophasé au démarreur. |  |
| Check source of power. Check overloads, fuses, controls, etc. | Vérifiez la source d'énergie. Vérifier les surcharges, les fusibles, les commandes, etc. |  |
| ⚠ Sécurité p. 13 : WARNING: Do not touch electrical connections before you first ensure that power has been disconnected. Electrical shock can cause serious or fatal injury. | AVERTISSEMENT : ne touchez pas les connexions électriques avant de vous être assuré que l'alimentation électrique est coupée. Un choc électrique peut causer des blessures graves ou mortelles. | relue à la main ; proposée par le modèle : « ATTENTION: Ne touchez pas les connexions électriques avant de vous assurer que l'alimentation a été déconnectée. Les chocs électriques peuvent causer des blessures graves ou mortelles. » |

## MN403, p. 14 : Excessive humming

| Texte du manuel | Traduction | À vérifier |
|---|---|---|
| Excessive humming | Excessive humming | **rejetée, texte du manuel seul affiché** : terme absent (humming = bourdonnement) ; proposée : « Brûlures excessives » |
| High Voltage. | Haute tension. |  |
| Check input line connections. | Vérifiez les connexions de la ligne d'entrée. |  |
| Eccentric airgap. | Entrefer excentrique. |  |
| Have motor serviced at local Baldor service center. | Faites réparer votre moteur au centre de service local de Baldor. |  |

## MN403, p. 14 : Motor Over Heating

| Texte du manuel | Traduction | À vérifier |
|---|---|---|
| Motor Over Heating | Surchauffe des moteurs |  |
| Overload. Compare actual amps (measured) with nameplate rating. | Surcharge. Comparer les amplis réels (mesurés) avec la cote plaque signalétique. |  |
| Locate and remove source of excessive friction in motor or load. Reduce load or replace with motor of greater capacity. | Localiser et enlever la source de frottement excessif dans le moteur ou la charge. Réduire la charge ou le remplacement par un moteur de plus grande capacité. |  |
| Single Phasing. | Marche en monophasé. |  |
| Check current at all phases (should be approximately equal) to isolate and correct the problem. | Vérifier le courant à toutes les phases (doit être approximativement égal) pour isoler et corriger le problème. |  |
| Improper ventilation. | Mauvaise ventilation. |  |
| Check external cooling fan to be sure air is moving properly across cooling fins. Excessive dirt build-up on motor. Clean motor. | Vérifiez le ventilateur de refroidissement externe pour être sûr que l'air se déplace correctement sur les ailettes de refroidissement. L'accumulation excessive de saleté sur le moteur. Moteur propre. |  |
| Unbalanced voltage. | Tension déséquilibrée. |  |
| Check voltage at all phases (should be approximately equal) to isolate and correct the problem. | Vérifier la tension à toutes les phases (doit être approximativement égale) pour isoler et corriger le problème. |  |
| Rotor rubbing on stator. | Rotor frottant sur le stator. |  |
| Check airgap clearance and bearings. Tighten Thru Bolts. | Check airgap clearance and bearings. Tighten Thru Bolts. | **rejetée, texte du manuel seul affiché** : terme absent (airgap = entrefer) ; proposée : « Vérifiez le dégagement d'air et les roulements. Resserrez les boulons de Thru. » |
| Over voltage or under voltage. | Surtension ou sous tension. |  |
| Check input voltage at each phase to motor. | Vérifiez la tension d'entrée à chaque phase du moteur. |  |
| Open stator winding. | Ouvrir l'enroulement du stator. |  |
| Check stator resistance at all three phases for balance. | Vérifier la résistance du stator aux trois phases pour l'équilibre. |  |
| Grounded winding. | Enroulement à la terre. |  |
| Perform dielectric test and repair as required. | Effectuer des essais et des réparations diélectriques au besoin. |  |
| Improper connections. | Mauvaises connexions. |  |
| Inspect all electrical connections for proper termination, clearance, mechanical strength and electrical continuity. Refer to motor lead connection diagram. | Inspecter toutes les connexions électriques pour une bonne terminaison, dégagement, résistance mécanique et continuité électrique. Reportez-vous au diagramme de connexion de la tête du moteur. |  |

## MN403, p. 14 : Bearing Over Heating

| Texte du manuel | Traduction | À vérifier |
|---|---|---|
| Bearing Over Heating | Surchauffe des roulements |  |
| Misalignment. | Désalignement. |  |
| Check and align motor and driven equipment. | Vérifier et aligner l'équipement moteur et entraîné. |  |
| Excessive belt tension. | Tension de courroie excessive. |  |
| Reduce belt tension to proper point for load. | Réduisez la tension de courroie au point approprié pour la charge. |  |
| Excessive end thrust. | Excessive poussée axiale. |  |
| Reduce the end thrust from driven machine. | Réduire la poussée axiale de la machine entraînée. |  |
| Excessive grease in bearing. | Graisse excessive dans le roulement. |  |
| Remove grease until cavity is approximately 3/4 filled. | Retirer la graisse jusqu'à ce que la cavité soit environ 3/4 remplie. |  |
| Insufficient grease in bearing. | Graisse insuffisante dans le roulement. |  |
| Add grease until cavity is approximately 3/4 filled. | Ajouter la graisse jusqu'à ce que la cavité soit environ 3/4 remplie. |  |
| Dirt in bearing. | Dirt in bearing. | **rejetée, texte du manuel seul affiché** : terme absent (dirt = saleté) ; proposée : « C'est la merde dans le roulement. » |
| Clean bearing cavity and bearing. Repack with correct grease until cavity is approximately 3/4 filled. | Nettoyer la cavité des roulements et les roulements. Reconditionner avec la graisse correcte jusqu'à ce que la cavité soit environ 3/4 rempli. |  |

## MN403, p. 14 : Vibration

| Texte du manuel | Traduction | À vérifier |
|---|---|---|
| Vibration | Vibrations |  |
| Misalignment. | Désalignement. |  |
| Check and align motor and driven equipment. | Vérifier et aligner l'équipement moteur et entraîné. |  |
| Rubbing between rotating parts and stationary parts. | Le frottement entre les parties tournantes et les parties stationnaires. |  |
| Isolate and eliminate cause of rubbing. | Isoler et éliminer la cause du frottement. |  |
| Rotor out of balance. | Rotor hors de l'équilibre. |  |
| Have rotor balance checked are repaired atyour Baldor Service Center. | Faites vérifier l'équilibre du rotor sont réparés dans votre centre de service Baldor. |  |
| Resonance. | Résonance. |  |
| Tune system or contact your Baldor Service Center for assistance. | Système d'écoute ou contactez votre centre de service Baldor pour obtenir de l'aide. |  |

## MN403, p. 14 : Noise

| Texte du manuel | Traduction | À vérifier |
|---|---|---|
| Noise | Bruit |  |
| Foreign material in air gap or ventilation openings. | Matériaux étrangers dans les ouvertures d'entrefer ou de ventilation. |  |
| Remove rotor and foreign material. Reinstall rotor. Check insulation integrity. Clean ventilation openings. | Retirez le rotor et le matériau étranger. Réinstaller le rotor. Vérifier l'intégrité de l'isolation. Nettoyer les ouvertures de ventilation. |  |

## MN403, p. 14 : Growling or whining

| Texte du manuel | Traduction | À vérifier |
|---|---|---|
| Growling or whining | grondement ou sifflement |  |
| Bad bearing. | Mauvais roulement. |  |
| Replace bearing. Clean all grease from cavity and new bearing. Repack with correct grease until cavity is approximately 3/4 filled. | Remplacez le roulement. Nettoyer toute la graisse de la cavité et du nouveau roulement. Reconditionner avec la graisse correcte jusqu'à ce que la cavité soit environ 3/4 rempli. |  |

## MN408, p. 25 : Motor will not start

| Texte du manuel | Traduction | À vérifier |
|---|---|---|
| Motor will not start | Le moteur ne démarre pas |  |
| Usually caused by line trouble, such as, single phasing at the starter. | Habituellement causé par des problèmes de ligne, comme, marche en monophasé au démarreur. |  |
| Check source of power. Check overloads, fuses, controls, etc. | Vérifiez la source d'énergie. Vérifier les surcharges, les fusibles, les commandes, etc. |  |
| ⚠ Sécurité p. 21 : WARNING: Do not touch electrical connections before you first ensure that power has been disconnected. Electrical shock can cause serious or fatal injury. | AVERTISSEMENT : ne touchez pas les connexions électriques avant de vous être assuré que l'alimentation électrique est coupée. Un choc électrique peut causer des blessures graves ou mortelles. | relue à la main ; proposée par le modèle : « ATTENTION: Ne touchez pas les connexions électriques avant de vous assurer que l'alimentation a été déconnectée. Les chocs électriques peuvent causer des blessures graves ou mortelles. » |

## MN408, p. 25 : Excessive humming

| Texte du manuel | Traduction | À vérifier |
|---|---|---|
| Excessive humming | Excessive humming | **rejetée, texte du manuel seul affiché** : terme absent (humming = bourdonnement) ; proposée : « Brûlures excessives » |
| High Voltage. Eccentric airgap. | Haute tension. entrefer excentrique. |  |
| Check input line connections. Have motor serviced at local Baldor service center. | Vérifiez les connexions de la ligne d'entrée. Faites réparer votre moteur au centre de service local de Baldor. |  |

## MN408, p. 25 : Motor Over Heating

| Texte du manuel | Traduction | À vérifier |
|---|---|---|
| Motor Over Heating | Surchauffe des moteurs |  |
| Overload. Compare actual amps (measured) with nameplate rating. | Surcharge. Comparer les amplis réels (mesurés) avec la cote plaque signalétique. |  |
| Locate and remove source of excessive friction in motor or load. Reduce load or replace with motor of greater capacity. | Localiser et enlever la source de frottement excessif dans le moteur ou la charge. Réduire la charge ou le remplacement par un moteur de plus grande capacité. |  |
| Single Phasing. | Marche en monophasé. |  |
| Check current at all phases (should be approximately equal) to isolate and correct the problem. | Vérifier le courant à toutes les phases (doit être approximativement égal) pour isoler et corriger le problème. |  |
| Improper ventilation. | Mauvaise ventilation. |  |
| Check external cooling fan to be sure air is moving properly across cooling fins. Excessive dirt build-up on motor. Clean motor. | Vérifiez le ventilateur de refroidissement externe pour être sûr que l'air se déplace correctement sur les ailettes de refroidissement. L'accumulation excessive de saleté sur le moteur. Moteur propre. |  |
| Unbalanced voltage. | Tension déséquilibrée. |  |
| Check voltage at all phases (should be approximately equal) to isolate and correct the problem. | Vérifier la tension à toutes les phases (doit être approximativement égale) pour isoler et corriger le problème. |  |
| Rotor rubbing on stator. | Rotor frottant sur le stator. |  |
| Check air gap clearance and bearings. Tighten “Thru Bolts”. | Check air gap clearance and bearings. Tighten “Thru Bolts”. | **rejetée, texte du manuel seul affiché** : terme absent (air gap = entrefer) ; proposée : « Vérifier le dégagement d'air et les roulements. Attachez-vous à "Thru Bolts". » |
| Over voltage or under voltage. | Surtension ou sous tension. |  |
| Check input voltage at each phase to motor. | Vérifiez la tension d'entrée à chaque phase du moteur. |  |
| Open stator winding. | Ouvrir l'enroulement du stator. |  |
| Check stator resistance at all three phases for balance. | Vérifier la résistance du stator aux trois phases pour l'équilibre. |  |
| Grounded winding. | Enroulement à la terre. |  |
| Perform dielectric test and repair as required. | Effectuer des essais et des réparations diélectriques au besoin. |  |
| Improper connections. | Mauvaises connexions. |  |
| Inspect all electrical connections for proper termination, clearance, mechanical strength and electrical continuity. Refer to motor lead connection diagram. | Inspecter toutes les connexions électriques pour une bonne terminaison, dégagement, résistance mécanique et continuité électrique. Reportez-vous au diagramme de connexion de la tête du moteur. |  |

## MN408, p. 25 : Bearing Over Heating

| Texte du manuel | Traduction | À vérifier |
|---|---|---|
| Bearing Over Heating | Surchauffe des roulements |  |
| Misalignment. | Désalignement. |  |
| Check and align motor and driven equipment. | Vérifier et aligner l'équipement moteur et entraîné. |  |
| Excessive belt tension. | Tension de courroie excessive. |  |
| Reduce belt tension to proper point for load. | Réduisez la tension de courroie au point approprié pour la charge. |  |
| Excessive end thrust. | Excessive poussée axiale. |  |
| Reduce the end thrust from driven machine. | Réduire la poussée axiale de la machine entraînée. |  |
| Excessive grease in bearing. | Graisse excessive dans le roulement. |  |
| Remove grease until cavity is approximately 3/4 filled. | Retirer la graisse jusqu'à ce que la cavité soit environ 3/4 remplie. |  |
| Insufficient grease in bearing. | Graisse insuffisante dans le roulement. |  |
| Add grease until cavity is approximately 3/4 filled. | Ajouter la graisse jusqu'à ce que la cavité soit environ 3/4 remplie. |  |
| Dirt in bearing. | Dirt in bearing. | **rejetée, texte du manuel seul affiché** : terme absent (dirt = saleté) ; proposée : « C'est la merde dans le roulement. » |
| Clean bearing cavity and bearing. Repack with correct grease until cavity is approximately 3/4 filled. | Nettoyer la cavité des roulements et les roulements. Reconditionner avec la graisse correcte jusqu'à ce que la cavité soit environ 3/4 rempli. |  |

## MN408, p. 25 : Vibration

| Texte du manuel | Traduction | À vérifier |
|---|---|---|
| Vibration | Vibrations |  |
| Misalignment. | Désalignement. |  |
| Check and align motor and driven equipment. | Vérifier et aligner l'équipement moteur et entraîné. |  |
| Rubbing between rotating parts and stationary parts. | Le frottement entre les parties tournantes et les parties stationnaires. |  |
| Isolate and eliminate cause of rubbing. | Isoler et éliminer la cause du frottement. |  |
| Rotor out of balance. | Rotor hors de l'équilibre. |  |
| Have rotor balance checked are repaired at your Baldor Service Center. | Faites vérifier l'équilibre du rotor sont réparés à votre centre de service Baldor. |  |
| Resonance. | Résonance. |  |
| Tune system or contact your Baldor Service Center for assistance. | Système d'écoute ou contactez votre centre de service Baldor pour obtenir de l'aide. |  |

## MN408, p. 25 : Noise

| Texte du manuel | Traduction | À vérifier |
|---|---|---|
| Noise | Bruit |  |
| Foreign material in air gap or ventilation openings. | Matériaux étrangers dans les ouvertures d'entrefer ou de ventilation. |  |
| Remove rotor and foreign material. Reinstall rotor. Check insulation integrity. Clean ventilation openings. | Retirez le rotor et le matériau étranger. Réinstaller le rotor. Vérifier l'intégrité de l'isolation. Nettoyer les ouvertures de ventilation. |  |

## MN408, p. 25 : Growling or whining

| Texte du manuel | Traduction | À vérifier |
|---|---|---|
| Growling or whining | grondement ou sifflement |  |
| Bad bearing. | Mauvais roulement. |  |
| Replace bearing. Clean all grease from cavity and new bearing. Repack with correct grease until cavity is approximately 3/4 filled. | Remplacez le roulement. Nettoyer toute la graisse de la cavité et du nouveau roulement. Reconditionner avec la graisse correcte jusqu'à ce que la cavité soit environ 3/4 rempli. |  |
