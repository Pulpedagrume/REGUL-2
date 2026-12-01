# Cartographie mémoire de l'automate

[← Retour au README](../README.md) · [Version tableur](../table-adresses.csv) · [Analyse de risques](analyse-risques.md)

Automate simulé : régulation de tension d'un poste HTB/HTA (`plc/server.py`).

| Paramètre | Valeur |
|---|---|
| Protocole | Modbus TCP |
| Adresse / port | `0.0.0.0:502` par défaut (`--host`, `--port`) ; 5020 sous Linux/macOS sans droits root |
| Unit id | 1 |
| Adressage | base 0 (HR 0 = 40001 dans la notation des automates réels) |
| Cycle de scan | 200 ms |

## Coils (CO) : commandes, lecture / écriture (FC 01, 05, 15)

| Adresse | Symbole | Type | Unité / valeurs | Accès | Rôle |
|---|---|---|---|---|---|
| CO 0 | `CO_REGULATION` | bit | 0 = arrêté, 1 = en marche | L / E | Marche / arrêt du régleur en charge |
| CO 1 | `CO_AUTO` | bit | 0 = manuel, 1 = automatique | L / E | Mode de fonctionnement |
| CO 2 | `CO_TAP_UP` | bit | impulsion | L / E | Monter d'une prise (mode manuel), remis à 0 par l'automate |
| CO 3 | `CO_TAP_DOWN` | bit | impulsion | L / E | Descendre d'une prise (mode manuel), remis à 0 par l'automate |

## Discrete inputs (DI) : alarmes, lecture seule (FC 02)

| Adresse | Symbole | Type | Unité / valeurs | Accès | Rôle |
|---|---|---|---|---|---|
| DI 0 | `DI_LOW` | bit | 1 = alarme | L | Tension sous le seuil bas |
| DI 1 | `DI_HIGH` | bit | 1 = alarme | L | Tension au-dessus du seuil haut |
| DI 2 | `DI_LIMIT` | bit | 1 = butée | L | Prise en butée (1 ou 17) |
| DI 3 | `DI_REJECTED` | bit | 1 pendant 5 s | L | Une consigne hors plage vient d'être refusée |

## Holding registers (HR) : consignes, lecture / écriture (FC 03, 06, 16)

| Adresse | Symbole | Type | Unité / échelle | Plage acceptée | Défaut | Accès | Rôle |
|---|---|---|---|---|---|---|---|
| HR 0 | `HR_SETPOINT` | uint16 | V (x 1) | 19000 à 22000 | 20500 | L / E | Consigne de tension |
| HR 1 | `HR_DEADBAND` | uint16 | % x 100 | 70 à 500 (0,70 à 5,00 %) | 100 | L / E | Bande morte autour de la consigne |

Seuils déduits : seuil bas = consigne x (1 - bande), seuil haut = consigne x (1 + bande).
Avec les valeurs par défaut : 20 295 V à 20 705 V.

**Sécurité interne** : une valeur hors plage est ignorée. L'automate garde l'ancienne valeur,
la réécrit dans le registre et allume DI 3 pendant 5 s.

## Input registers (IR) : mesures, lecture seule (FC 04)

| Adresse | Symbole | Type | Unité / échelle | Accès | Rôle |
|---|---|---|---|---|---|
| IR 0 | `IR_VOLTAGE` | uint16 | V (x 1) | L | Tension de sortie du transformateur |
| IR 1 | `IR_TAP` | uint16 | 1 à 17 | L | Prise en cours (9 = neutre) |
| IR 2 | `IR_CURRENT` | uint16 | A (x 1) | L | Courant de charge du quartier |
| IR 3 | `IR_MINUTES` | uint16 | min depuis minuit | L | Heure simulée (1 s réelle = 6 min) |

Une adresse hors de ces blocs renvoie l'exception Modbus 2 (*Illegal data address*).
