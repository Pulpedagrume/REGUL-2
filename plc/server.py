"""Automate simulé : régulation de tension d'un poste HTB/HTA (Modbus TCP).

Lancement : uv run plc/server.py           (port 502)
            uv run plc/server.py --port 5020
Arrêt     : Ctrl+C
"""

import argparse
import asyncio

from pymodbus.server import ModbusTcpServer
from pymodbus.simulator import DataType, SimData, SimDevice

HOST = "127.0.0.1"  # écoute locale seulement : 0.0.0.0 exposerait l'automate au réseau
PORT = 502
DEVICE_ID = 1
CYCLE = 0.2  # durée d'un cycle de scan en secondes

# Carte mémoire (voir docs/cartographie-memoire.md)
CO_REGULATION = 0  # 1 = régleur en marche
CO_AUTO = 1  # 1 = automatique, 0 = manuel
CO_TAP_UP = 2  # bouton prise + (mode manuel)
CO_TAP_DOWN = 3  # bouton prise - (mode manuel)
DI_LOW = 0  # tension trop basse
DI_HIGH = 1  # tension trop haute
DI_LIMIT = 2  # prise en butée
DI_REJECTED = 3  # consigne refusée
HR_SETPOINT = 0  # consigne en V
HR_DEADBAND = 1  # bande morte en % x 100
IR_VOLTAGE = 0  # tension en V
IR_TAP = 1  # prise (1 à 17)
IR_CURRENT = 2  # courant en A
IR_MINUTES = 3  # heure simulée en minutes

# Codes fonction pour lire ou écrire dans la mémoire de l'automate
COILS, ENTREES, REGISTRES, MESURES = 1, 2, 3, 4

# Consignes acceptées (sécurité interne)
CONSIGNE_MIN = 19000
CONSIGNE_MAX = 22000
BANDE_MIN = 70  # 0,70 %
BANDE_MAX = 500  # 5,00 %
TEMPO = 5  # secondes hors des seuils avant de changer de prise

# Part de la pointe (950 A) consommée heure par heure, de 0 h à 23 h
PROFIL = [
    0.55,
    0.50,
    0.47,
    0.45,
    0.45,
    0.48,
    0.58,
    0.75,
    0.85,
    0.85,
    0.82,
    0.82,
    0.85,
    0.82,
    0.78,
    0.76,
    0.78,
    0.88,
    0.98,
    1.00,
    0.95,
    0.85,
    0.72,
    0.62,
]


def courant_cible(heure):
    """Courant consommé à cette heure (A), entre deux valeurs du profil."""
    h = int(heure)
    suivant = (h + 1) % 24
    part = PROFIL[h] + (PROFIL[suivant] - PROFIL[h]) * (heure - h)
    return 950 * part


def tension(prise, courant):
    """Tension de sortie (V) : 1,25 % par prise autour de la prise 9, moins 1 V par ampère."""
    return 20000 * (1 + 0.0125 * (prise - 9)) - courant


def seuils(consigne, bande):
    """Seuils bas et haut autour de la consigne."""
    ecart = consigne * bande / 10000
    return consigne - ecart, consigne + ecart


def consigne_valide(consigne, bande):
    """Sécurité interne : une consigne hors plage est refusée."""
    return CONSIGNE_MIN <= consigne <= CONSIGNE_MAX and BANDE_MIN <= bande <= BANDE_MAX


def changement_de_prise(etat, u, regulation, auto, plus, moins):
    """Décide s'il faut monter (+1), descendre (-1) ou ne rien faire (0)."""
    prise = etat["prise"]
    if not regulation:
        etat["attente"] = 0
        return 0

    if not auto:  # mode manuel : on obéit aux boutons
        etat["attente"] = 0
        if plus and prise < 17:
            return 1
        if moins and prise > 1:
            return -1
        return 0

    # mode automatique : on attend TEMPO secondes hors des seuils avant d'agir
    bas, haut = seuils(etat["consigne"], etat["bande"])
    if u < bas and prise < 17:
        besoin = 1
    elif u > haut and prise > 1:
        besoin = -1
    else:
        besoin = 0

    if besoin == 0:
        etat["attente"] = 0
        return 0
    etat["attente"] += CYCLE
    if etat["attente"] >= TEMPO:
        etat["attente"] = 0
        return besoin
    return 0


def creer_memoire():
    """4 coils, 4 entrées (DI), 2 registres (HR), 4 mesures (IR)."""
    return SimDevice(
        id=DEVICE_ID,
        simdata=(
            [SimData(0, count=4, values=False, datatype=DataType.BITS)],
            [SimData(0, count=4, values=False, datatype=DataType.BITS)],
            [SimData(0, count=2, values=0, datatype=DataType.REGISTERS)],
            [SimData(0, count=4, values=0, datatype=DataType.REGISTERS)],
        ),
    )


async def cycle_de_scan(serveur):
    etat = {
        "heure": 6.0,
        "prise": 9,
        "courant": courant_cible(6.0),
        "consigne": 20500,
        "bande": 100,
        "attente": 0,
        "refus": 0,
    }

    # au démarrage : régleur en marche, mode automatique, consignes par défaut
    await serveur.async_setValues(DEVICE_ID, COILS, CO_REGULATION, [True, True])
    await serveur.async_setValues(DEVICE_ID, REGISTRES, HR_SETPOINT, [etat["consigne"], etat["bande"]])
    compteur = 0

    while True:
        # 1. LIRE les commandes et les consignes
        regulation, auto, plus, moins = await serveur.async_getValues(DEVICE_ID, COILS, 0, 4)
        consigne, bande = await serveur.async_getValues(DEVICE_ID, REGISTRES, 0, 2)

        # 2. TRAITER
        consigne_refusee = False
        if consigne != etat["consigne"] or bande != etat["bande"]:
            if consigne_valide(consigne, bande):
                etat["consigne"] = consigne
                etat["bande"] = bande
            else:
                print(f"!! Consigne refusée : {consigne} V, bande {bande} -> on garde {etat['consigne']} V")
                consigne_refusee = True
                etat["refus"] = 5  # voyant allumé 5 s
        etat["refus"] = max(0, etat["refus"] - CYCLE)

        # le procédé : le temps avance, la charge suit sa courbe avec un peu d'inertie
        etat["heure"] = (etat["heure"] + 0.1 * CYCLE) % 24  # 1 s réelle = 6 min
        etat["courant"] += (courant_cible(etat["heure"]) - etat["courant"]) * CYCLE / 2
        u = tension(etat["prise"], etat["courant"])

        mouvement = changement_de_prise(etat, u, regulation, auto, plus, moins)
        if mouvement != 0:
            print(f"-> Prise {etat['prise']} -> {etat['prise'] + mouvement}")
            etat["prise"] += mouvement
            u = tension(etat["prise"], etat["courant"])
        bas, haut = seuils(etat["consigne"], etat["bande"])

        # 3. ÉCRIRE les mesures et les alarmes
        mesures = [round(u), etat["prise"], round(etat["courant"]), int(etat["heure"] * 60)]
        alarmes = [u < bas, u > haut, etat["prise"] in (1, 17), etat["refus"] > 0]
        await serveur.async_setValues(DEVICE_ID, MESURES, 0, mesures)
        await serveur.async_setValues(DEVICE_ID, ENTREES, 0, alarmes)
        if consigne_refusee:  # on remet la consigne réellement appliquée
            await serveur.async_setValues(DEVICE_ID, REGISTRES, 0, [etat["consigne"], etat["bande"]])
        if plus or moins:  # les boutons sont des impulsions : remise à 0
            await serveur.async_setValues(DEVICE_ID, COILS, CO_TAP_UP, [False, False])

        compteur += 1
        if compteur % 5 == 0:  # une ligne par seconde
            mode = "AUTO" if auto else "MANUEL"
            print(
                f"{mesures[3] // 60:02d}h{mesures[3] % 60:02d} | U = {round(u)} V | prise {etat['prise']} | "
                f"{round(etat['courant'])} A | {mode}"
            )

        await asyncio.sleep(CYCLE)


async def main(host, port):
    serveur = ModbusTcpServer(creer_memoire(), address=(host, port))
    await serveur.serve_forever(background=True)
    print(f"Automate démarré sur {host}:{port} (Ctrl+C pour arrêter)")
    try:
        await cycle_de_scan(serveur)
    finally:
        await serveur.shutdown()
        print("Automate arrêté.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Automate simulé : régulation de tension (Modbus TCP).")
    parser.add_argument("--host", default=HOST, help="adresse d'écoute")
    parser.add_argument("--port", type=int, default=PORT, help="port Modbus TCP")
    args = parser.parse_args()
    try:
        asyncio.run(main(args.host, args.port))
    except KeyboardInterrupt:
        pass
