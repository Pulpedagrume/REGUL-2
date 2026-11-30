"""Réglages communs à tous les programmes (automate, simulation, lire)."""

# Réseau Modbus : les clients (simulation, lire.py) se connectent à l'automate
HOST = "127.0.0.1"
PORT = 502

CYCLE_S = 0.1            # durée d'un cycle de l'automate et de la simulation (s)

# Prises du régleur en charge
TAP_MIN = 1
TAP_MAX = 17

# Réglages de l'automate au démarrage (modifiables ensuite depuis l'IHM)
SETPOINT_DEFAULT_V = 20500      # consigne de tension (V)
DEADBAND_DEFAULT_PC = 1.0       # bande morte : +/- 1 % autour de la consigne
DELAY_1_DEFAULT_S = 10          # attente avant la 1re manoeuvre (s)
DELAY_2_DEFAULT_S = 5           # attente avant les manoeuvres suivantes (s)

# Plages autorisées : l'automate ramène toute valeur hors plage dans la plage
SETPOINT_RANGE_V = (19000, 22000)
# Une prise vaut 1,25 % : une bande plus étroite que +/- 0,7 % ferait "pomper" le régleur
DEADBAND_RANGE_PC = (0.7, 5.0)
DELAY_RANGE_S = (1, 120)
