"""Serveur Modbus TCP : la mémoire de l'automate.

Les trois programmes ne se parlent qu'à travers cette mémoire :

    Simulation  <---->  MÉMOIRE MODBUS (dans l'automate)  <---->  IHM (lire.py, Node-RED)

Un client Modbus ne peut écrire que dans les COILS et les HOLDING REGISTERS.
Les discrete inputs et les input registers sont en lecture seule pour lui :
c'est pourquoi toute la carte est dans ces deux zones.

Carte mémoire (adresses en base 0, voir aussi table-adresses.csv)

    COILS (bits)
      0  CO_REGULATION      IHM -> automate    1 = régulation allumée
      1  CO_AUTO_MODE       IHM <-> automate   1 = automatique, 0 = manuel
      2  CO_TAP_UP          IHM -> automate    bouton prise + (impulsion, mode manuel)
      3  CO_TAP_DOWN        IHM -> automate    bouton prise - (impulsion, mode manuel)
      4  CO_ACK             IHM -> automate    acquittement du défaut (impulsion)
      5  CO_ORDER_UP        automate -> simulation   ordre "monter d'une prise"
      6  CO_ORDER_DOWN      automate -> simulation   ordre "descendre d'une prise"
      7  CO_MOVING          simulation -> automate   régleur en train de manoeuvrer
      8  CO_ALARM_LOW       automate -> IHM    tension sous le seuil bas
      9  CO_ALARM_HIGH      automate -> IHM    tension au-dessus du seuil haut
     10  CO_LIMIT           automate -> IHM    prise en butée (1 ou 17)
     11  CO_FAULT           automate -> IHM    défaut régleur (manoeuvre trop longue)
     12  CO_BLOCKED         automate -> IHM    tension trop basse : régulation bloquée
     13  CO_LIVE            IHM -> simulation  1 = vie réelle, 0 = curseurs de l'IHM

    HOLDING REGISTERS (mots de 16 bits, entiers)
      0  HR_THRESHOLD_HIGH  automate -> IHM    seuil haut calculé (V) = consigne + bande morte
      1  HR_THRESHOLD_LOW   automate -> IHM    seuil bas calculé (V) = consigne - bande morte
      2  HR_VOLTAGE         simulation -> automate   tension mesurée (V)
      3  HR_TAP             simulation -> automate   prise en cours (1 à 17)
      4  HR_CURRENT         simulation <-> IHM courant de charge (A) ; l'IHM l'écrit en mode curseurs
      5  HR_MINUTES         simulation -> IHM  heure simulée, en minutes depuis minuit (0 à 1439)
      6  HR_DAY             simulation <-> IHM jour de l'année (1 à 365)
      7  HR_STEP            automate -> IHM    étape de l'automate (STEP_*)
      8  HR_TIME_LEFT       automate -> IHM    secondes avant l'ordre (attente)
      9  HR_COUNT           automate -> IHM    nombre de manoeuvres faites
     10  HR_ALIVE           automate -> IHM    +1 à chaque cycle (l'automate tourne)
     11  HR_SETPOINT        IHM -> automate    consigne de tension (V)
     12  HR_DEADBAND        IHM -> automate    bande morte (% x 100 : 100 = 1,00 %)
     13  HR_DELAY_1         IHM -> automate    attente avant la 1re manoeuvre (s)
     14  HR_DELAY_2         IHM -> automate    attente avant les manoeuvres suivantes (s)
     15  HR_TARGET_TAP      simulation -> IHM  prise visée pendant une manoeuvre (0 au repos)
     16  HR_HTB             simulation <-> IHM tension du réseau HTB (kV x 10 : 630 = 63,0 kV)
     17  HR_TEMPERATURE     simulation -> IHM  température (°C x 10, entier signé : complément à 2)
"""

import threading

from pymodbus.exceptions import ModbusException
from pymodbus.server import StartTcpServer
from pymodbus.simulator import DataType, SimData, SimDevice

import config

# ---------------------------------------------------------------------------
# Adresses : LE SEUL endroit où elles sont écrites
# ---------------------------------------------------------------------------
CO_REGULATION = 0
CO_AUTO_MODE = 1
CO_TAP_UP = 2
CO_TAP_DOWN = 3
CO_ACK = 4
CO_ORDER_UP = 5
CO_ORDER_DOWN = 6
CO_MOVING = 7
CO_ALARM_LOW = 8
CO_ALARM_HIGH = 9
CO_LIMIT = 10
CO_FAULT = 11
CO_BLOCKED = 12
CO_LIVE = 13
NB_COILS = 14

HR_THRESHOLD_HIGH = 0
HR_THRESHOLD_LOW = 1
HR_VOLTAGE = 2
HR_TAP = 3
HR_CURRENT = 4
HR_MINUTES = 5
HR_DAY = 6
HR_STEP = 7
HR_TIME_LEFT = 8
HR_COUNT = 9
HR_ALIVE = 10
HR_SETPOINT = 11
HR_DEADBAND = 12
HR_DELAY_1 = 13
HR_DELAY_2 = 14
HR_TARGET_TAP = 15
HR_HTB = 16
HR_TEMPERATURE = 17
NB_REGISTERS = 18

# Échelles : valeur Modbus = valeur réelle x échelle
SCALE_DEADBAND = 100        # % x 100
SCALE_HTB = 10              # kV x 10
SCALE_TEMPERATURE = 10      # °C x 10

# Valeurs possibles de HR_STEP (étapes de l'automate)
STEP_WAIT = 0       # attente : rien à faire
STEP_DELAY = 1      # temporisation avant l'ordre
STEP_ORDER = 2      # ordre envoyé, on attend que le régleur le prenne
STEP_MOVING = 3     # le régleur manoeuvre
STEP_FAULT = 4      # défaut : manoeuvre trop longue

DEVICE_ID = 1       # numéro d'esclave (celui des clients pymodbus par défaut)


def build_device() -> SimDevice:
    """Décrit la mémoire : tout est à 0 / False au démarrage."""
    # Ordre imposé par pymodbus : coils, discrete inputs, holding registers, input registers
    return SimDevice(
        id=DEVICE_ID,
        simdata=(
            [SimData(0, count=NB_COILS, values=False, datatype=DataType.BITS)],
            [SimData(0, count=1, values=False, datatype=DataType.BITS)],        # inutilisé (pymodbus refuse un bloc vide)
            [SimData(0, count=NB_REGISTERS, values=0, datatype=DataType.REGISTERS)],
            [SimData(0, count=1, values=0, datatype=DataType.REGISTERS)],       # inutilisé
        ),
    )


def start_server() -> None:
    """Lance le serveur dans un thread : le programme principal reste libre."""
    thread = threading.Thread(
        target=StartTcpServer,
        kwargs={"context": build_device(), "address": ("0.0.0.0", config.PORT)},
        daemon=True,    # le thread s'arrête avec le programme
    )
    thread.start()


# ---------------------------------------------------------------------------
# Aides pour les clients (automate, simulation, lire) : lire et écrire sans surprise
# ---------------------------------------------------------------------------
def check(reponse):
    """pymodbus ne lève pas toujours d'erreur : on le fait ici pour ne rien rater."""
    if reponse.isError():
        raise ModbusException(f"réponse en erreur : {reponse}")
    return reponse


def read_bits(client, address, count):
    """Lit `count` coils à partir de `address` (liste de True/False)."""
    return check(client.read_coils(address, count=count, device_id=DEVICE_ID)).bits[:count]


def read_registers(client, address, count):
    """Lit `count` holding registers à partir de `address` (liste d'entiers)."""
    return check(client.read_holding_registers(address, count=count, device_id=DEVICE_ID)).registers


def write_bits(client, address, values):
    """Écrit une liste de coils à partir de `address`."""
    check(client.write_coils(address, values, device_id=DEVICE_ID))


def write_registers(client, address, values):
    """Écrit une liste de holding registers à partir de `address`."""
    check(client.write_registers(address, values, device_id=DEVICE_ID))


def main() -> None:
    """Lance seulement le serveur (utile pour tester). Le vrai démarrage est dans automate.py."""
    StartTcpServer(context=build_device(), address=("0.0.0.0", config.PORT))


if __name__ == "__main__":
    main()
