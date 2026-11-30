"""Petite IHM en console : affiche l'état de l'automate chaque seconde.

    uv run lire.py                       affichage seul
    uv run lire.py manuel                envoie une commande, puis affiche
    uv run lire.py consigne 21000        écrit un réglage, puis affiche

Commandes : auto, manuel, plus, moins, ack (acquitter le défaut), reg_on, reg_off,
            live (vie réelle), curseurs
Réglages  : consigne (V), bande (%, par exemple 1.5), t1 (s), t2 (s), jour (1 à 365),
            htb (kV), charge (A)   -- htb et charge ne servent qu'en mode curseurs
"""

import sys
import time

from pymodbus.client import ModbusTcpClient

import config
from serveur import (
    CO_ACK, CO_AUTO_MODE, CO_BLOCKED, CO_FAULT, CO_LIMIT, CO_LIVE, CO_REGULATION,
    CO_TAP_DOWN, CO_TAP_UP,
    HR_COUNT, HR_CURRENT, HR_DAY, HR_DEADBAND, HR_DELAY_1, HR_DELAY_2, HR_HTB, HR_MINUTES,
    HR_SETPOINT, HR_STEP, HR_TAP, HR_TARGET_TAP, HR_TEMPERATURE, HR_THRESHOLD_HIGH,
    HR_THRESHOLD_LOW, HR_VOLTAGE,
    NB_COILS, NB_REGISTERS, SCALE_DEADBAND, SCALE_HTB, SCALE_TEMPERATURE,
    read_bits, read_registers, write_bits, write_registers,
)

COMMANDES = {
    "auto": (CO_AUTO_MODE, True),
    "manuel": (CO_AUTO_MODE, False),
    "plus": (CO_TAP_UP, True),
    "moins": (CO_TAP_DOWN, True),
    "ack": (CO_ACK, True),
    "reg_on": (CO_REGULATION, True),
    "reg_off": (CO_REGULATION, False),
    "live": (CO_LIVE, True),
    "curseurs": (CO_LIVE, False),
}
# nom : (registre, échelle) -- la valeur écrite est valeur x échelle
REGLAGES = {
    "consigne": (HR_SETPOINT, 1),
    "bande": (HR_DEADBAND, SCALE_DEADBAND),
    "t1": (HR_DELAY_1, 1),
    "t2": (HR_DELAY_2, 1),
    "jour": (HR_DAY, 1),
    "htb": (HR_HTB, SCALE_HTB),
    "charge": (HR_CURRENT, 1),
}
ETAPES = ["ATTENTE", "TEMPO", "ORDRE", "MANOEUVRE", "DEFAUT"]


def signed(value):
    """Un registre est non signé : on rétablit le signe (la température peut être négative)."""
    return value - 65536 if value > 32767 else value


def main():
    with ModbusTcpClient(config.HOST, port=config.PORT) as client:
        if len(sys.argv) == 2:                      # une commande
            nom = sys.argv[1]
            if nom not in COMMANDES:
                print(f"Commande inconnue : {nom}. Choix : {', '.join(COMMANDES)}")
                return
            adresse, valeur = COMMANDES[nom]
            write_bits(client, adresse, [valeur])
            print(f"Commande envoyee : {nom}")
        elif len(sys.argv) == 3:                    # un réglage
            nom = sys.argv[1]
            if nom not in REGLAGES:
                print(f"Reglage inconnu : {nom}. Choix : {', '.join(REGLAGES)}")
                return
            adresse, echelle = REGLAGES[nom]
            write_registers(client, adresse, [round(float(sys.argv[2]) * echelle)])
            print(f"Reglage envoye : {nom} = {sys.argv[2]}")

        while True:
            co = read_bits(client, 0, NB_COILS)
            hr = read_registers(client, 0, NB_REGISTERS)
            visee = f" -> {hr[HR_TARGET_TAP]}" if hr[HR_TARGET_TAP] else ""
            print(f"{hr[HR_MINUTES] // 60:02d}:{hr[HR_MINUTES] % 60:02d} jour {hr[HR_DAY]:3d} | "
                  f"{'VIE REELLE' if co[CO_LIVE] else 'CURSEURS'} | "
                  f"U = {hr[HR_VOLTAGE]} V (seuils {hr[HR_THRESHOLD_LOW]} a {hr[HR_THRESHOLD_HIGH]}) | "
                  f"prise {hr[HR_TAP]:2d}{visee} | HTB {hr[HR_HTB] / SCALE_HTB:.1f} kV | "
                  f"charge {hr[HR_CURRENT]} A | {signed(hr[HR_TEMPERATURE]) / SCALE_TEMPERATURE:.1f} C | "
                  f"{'AUTO' if co[CO_AUTO_MODE] else 'MANUEL'} | {ETAPES[hr[HR_STEP]]} | "
                  f"manoeuvres {hr[HR_COUNT]} | "
                  f"defaut={co[CO_FAULT]} butee={co[CO_LIMIT]} bloque={co[CO_BLOCKED]}")
            time.sleep(1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
