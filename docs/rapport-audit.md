# Rapport d'audit Modbus TCP

Rapport du 30/11/2026 à 16:16 à partir de `logs/audit.log`.

## Constats

- 33 actions journalisées, dont 13 écritures.
- Aucune authentification n'a été demandée : toutes les lectures ont abouti.
- Les écritures sont acceptées par le protocole ; seul l'automate peut les refuser.

## Écritures réalisées

- `2026-11-30 16:13:41 | write coil 0=0 -> acceptée par le protocole`
- `2026-11-30 16:14:43 | write coil 0=1 -> acceptée par le protocole`
- `2026-11-30 16:14:46 | write coil 1=0 -> acceptée par le protocole`
- `2026-11-30 16:14:46 | write coil 3=1 -> acceptée par le protocole`
- `2026-11-30 16:14:46 | write coil 3=1 -> acceptée par le protocole`
- `2026-11-30 16:14:47 | write coil 3=1 -> acceptée par le protocole`
- `2026-11-30 16:14:47 | write coil 3=1 -> acceptée par le protocole`
- `2026-11-30 16:14:47 | write coil 3=1 -> acceptée par le protocole`
- `2026-11-30 16:14:48 | write coil 3=1 -> acceptée par le protocole`
- `2026-11-30 16:14:49 | write coil 1=1 -> acceptée par le protocole`
- `2026-11-30 16:15:16 | write register 0=22000 -> acceptée par le protocole`
- `2026-11-30 16:16:08 | write register 0=20500 -> acceptée par le protocole`
- `2026-11-30 16:16:09 | write register 0=30000 -> acceptée par le protocole`

## Contre-mesures proposées

- Segmenter le réseau en zones et conduits (IEC 62443).
- Pare-feu qui filtre les codes fonction d'écriture (05, 06, 15, 16).
- Liste blanche des clients autorisés à écrire.
- Modbus/TCP Security (TLS, port 802).
- Bornage des consignes dans l'automate (déjà en place).
- Détection d'intrusion : alerter sur une commande que l'IHM n'a pas envoyée.
