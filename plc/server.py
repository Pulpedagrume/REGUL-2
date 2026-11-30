"""Automate simulé : régulation de tension d'un poste HTB/HTA, en Modbus TCP.

Lancement :  uv run plc/server.py                 (écoute sur 0.0.0.0:502)
             uv run plc/server.py --port 5020     (Linux / macOS sans droits root)
Arrêt     :  Ctrl+C

Le procédé : un transformateur 63 kV / 20 kV alimente un quartier. Quand la
consommation monte, la tension de sortie baisse. Un régleur en charge change
la prise du transformateur (17 prises, 1,25 % de tension par prise) pour
garder la tension près d'une consigne.

Le programme tourne en cycle de scan, comme un vrai automate :
    1. LIRE     les commandes (coils) et les consignes (holding registers)
    2. TRAITER  faire évoluer le procédé, décider s'il faut changer de prise
    3. ÉCRIRE   les mesures (input registers) et les alarmes (discrete inputs)

Carte mémoire (base 0) : voir docs/cartographie-memoire.md.
"""

import argparse
import asyncio
import time

from pymodbus.server import ModbusTcpServer
from pymodbus.simulator import DataType, SimData, SimDevice

# ---------------------------------------------------------------------------
# Réseau
# ---------------------------------------------------------------------------
HOST = "0.0.0.0"
PORT = 502
DEVICE_ID = 1  # numéro d'esclave (unit id)
CYCLE_S = 0.2  # période du cycle de scan (s)

# ---------------------------------------------------------------------------
# Carte mémoire (adresses en base 0)
# ---------------------------------------------------------------------------
# Coils (lecture / écriture) : les commandes
CO_REGULATION = 0  # 1 = régleur en marche, 0 = arrêté
CO_AUTO = 1  # 1 = automatique, 0 = manuel
CO_TAP_UP = 2  # impulsion : monter d'une prise (mode manuel)
CO_TAP_DOWN = 3  # impulsion : descendre d'une prise (mode manuel)
NB_CO = 4
# Discrete inputs (lecture seule) : les alarmes
DI_LOW = 0  # tension sous le seuil bas
DI_HIGH = 1  # tension au-dessus du seuil haut
DI_LIMIT = 2  # prise en butée (1 ou 17)
DI_REJECTED = 3  # une consigne hors plage vient d'être refusée
NB_DI = 4
# Holding registers (lecture / écriture) : les consignes
HR_SETPOINT = 0  # consigne de tension, en V
HR_DEADBAND = 1  # bande morte, en % x 100 (100 = 1,00 %)
NB_HR = 2
# Input registers (lecture seule) : les mesures
IR_VOLTAGE = 0  # tension de sortie, en V
IR_TAP = 1  # prise en cours (1 à 17)
IR_CURRENT = 2  # courant de charge, en A
IR_MINUTES = 3  # heure simulée, en minutes depuis minuit
NB_IR = 4

# Codes fonction utilisés par le programme pour accéder à sa propre mémoire
FC_CO, FC_DI, FC_HR, FC_IR = 1, 2, 3, 4

# ---------------------------------------------------------------------------
# Procédé
# ---------------------------------------------------------------------------
U_NOMINAL_V = 20000  # tension à vide en prise 9
TAP_MIN, TAP_NEUTRAL, TAP_MAX = 1, 9, 17
TAP_STEP = 0.0125  # 1,25 % de tension par prise
DROP_V_PER_A = 1.0  # pertes : 1 V de chute par ampère de charge
I_PEAK_A = 950  # courant à la pointe du soir (19 h)
LOAD_TAU_S = 2.0  # inertie de la charge : elle suit sa cible en quelques secondes
HOURS_PER_SECOND = 0.1  # temps accéléré : 1 s réelle = 6 min (une journée = 4 min)
START_HOUR = 6.0
# Part de la pointe consommée, heure par heure (0 h à 23 h) : creux à 4 h, pointes à 9 h et 19 h
DAILY_PROFILE = [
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

# ---------------------------------------------------------------------------
# Régulation et sécurité interne
# ---------------------------------------------------------------------------
SETPOINT_DEFAULT_V = 20500
SETPOINT_RANGE_V = (19000, 22000)  # consigne acceptée
DEADBAND_DEFAULT = 100  # 1,00 %
DEADBAND_RANGE = (70, 500)  # 0,70 à 5,00 % : en dessous, le régleur « pomperait »
DELAY_S = 5.0  # attente hors des seuils avant de changer de prise
REJECT_ALARM_S = 5.0  # durée du voyant « consigne refusée »


def clamp(value, low, high):
    """Ramène une valeur entre deux bornes."""
    return max(low, min(high, value))


class Poste:
    """Le procédé physique : la charge du quartier et la tension du transformateur."""

    def __init__(self, hour=START_HOUR, tap=TAP_NEUTRAL):
        self.hour = hour
        self.tap = tap
        self.current = self.target_current()

    def target_current(self):
        """Courant que le quartier consomme à cette heure (A), interpolé entre deux heures."""
        h = int(self.hour) % 24
        frac = self.hour - int(self.hour)
        share = DAILY_PROFILE[h] + (DAILY_PROFILE[(h + 1) % 24] - DAILY_PROFILE[h]) * frac
        return I_PEAK_A * share

    def step(self, dt):
        """Fait avancer le temps de dt secondes réelles."""
        self.hour = (self.hour + HOURS_PER_SECOND * dt) % 24
        # Inertie : le courant rejoint progressivement sa valeur cible
        self.current += (self.target_current() - self.current) * min(1.0, dt / LOAD_TAU_S)

    @property
    def voltage(self):
        """Tension de sortie (V) : effet de la prise, moins la chute due à la charge."""
        no_load = U_NOMINAL_V * (1 + TAP_STEP * (self.tap - TAP_NEUTRAL))
        return max(0.0, no_load - DROP_V_PER_A * self.current)


class Regulateur:
    """La logique de l'automate. Aucun réseau ici : on peut la tester seule (tests/test_plc.py)."""

    def __init__(self):
        self.setpoint = SETPOINT_DEFAULT_V
        self.deadband = DEADBAND_DEFAULT
        self.wait_s = 0.0  # temps passé hors des seuils
        self.reject_s = 0.0  # temps restant d'affichage du voyant « refusée »

    @property
    def low(self):
        return self.setpoint * (1 - self.deadband / 10000)

    @property
    def high(self):
        return self.setpoint * (1 + self.deadband / 10000)

    def set_settings(self, setpoint, deadband):
        """Sécurité interne : une consigne hors plage est ignorée.

        Renvoie True si les valeurs demandées sont acceptées, False si au moins une
        est refusée (les anciennes valeurs sont alors conservées).
        """
        accepted = True
        if setpoint != self.setpoint:
            if SETPOINT_RANGE_V[0] <= setpoint <= SETPOINT_RANGE_V[1]:
                self.setpoint = setpoint
            else:
                accepted = False
        if deadband != self.deadband:
            if DEADBAND_RANGE[0] <= deadband <= DEADBAND_RANGE[1]:
                self.deadband = deadband
            else:
                accepted = False
        if not accepted:
            self.reject_s = REJECT_ALARM_S
        return accepted

    def cycle(self, voltage, tap, regulation, auto, tap_up, tap_down, dt):
        """Un cycle : renvoie le mouvement de prise à faire (+1, -1 ou 0)."""
        self.reject_s = max(0.0, self.reject_s - dt)
        if not regulation:  # régleur arrêté : plus aucun mouvement
            self.wait_s = 0.0
            return 0
        if not auto:  # mode manuel : les impulsions commandent
            self.wait_s = 0.0
            if tap_up and tap < TAP_MAX:
                return +1
            if tap_down and tap > TAP_MIN:
                return -1
            return 0
        # Mode automatique : hors des seuils pendant DELAY_S, on change de prise
        if voltage < self.low and tap < TAP_MAX:
            need = +1
        elif voltage > self.high and tap > TAP_MIN:
            need = -1
        else:
            need = 0
        if need == 0:
            self.wait_s = 0.0
            return 0
        self.wait_s += dt
        if self.wait_s >= DELAY_S:
            self.wait_s = 0.0
            return need
        return 0


def build_device():
    """La mémoire de l'automate : 4 coils, 4 discrete inputs, 2 holding registers, 4 input registers."""
    return SimDevice(
        id=DEVICE_ID,
        simdata=(
            [SimData(0, count=NB_CO, values=False, datatype=DataType.BITS)],
            [SimData(0, count=NB_DI, values=False, datatype=DataType.BITS)],
            [SimData(0, count=NB_HR, values=0, datatype=DataType.REGISTERS)],
            [SimData(0, count=NB_IR, values=0, datatype=DataType.REGISTERS)],
        ),
    )


async def scan(server):
    """Cycle de scan : LIRE -> TRAITER -> ÉCRIRE, toutes les CYCLE_S secondes."""
    poste = Poste()
    regulateur = Regulateur()

    # Valeurs de départ : régleur en marche, mode automatique, consignes par défaut
    await server.async_setValues(DEVICE_ID, FC_CO, CO_REGULATION, [True, True])
    await server.async_setValues(DEVICE_ID, FC_HR, HR_SETPOINT, [regulateur.setpoint, regulateur.deadband])

    last = time.monotonic()
    last_print = 0.0
    while True:
        now = time.monotonic()
        dt, last = now - last, now

        # ---------- 1. LIRE ----------
        regulation, auto, tap_up, tap_down = await server.async_getValues(DEVICE_ID, FC_CO, 0, NB_CO)
        setpoint, deadband = await server.async_getValues(DEVICE_ID, FC_HR, 0, NB_HR)

        # ---------- 2. TRAITER ----------
        if not regulateur.set_settings(setpoint, deadband):
            print(
                f"!! Consigne refusée (hors plage) : consigne {setpoint} V, bande {deadband / 100:.2f} % "
                f"-> on garde {regulateur.setpoint} V, {regulateur.deadband / 100:.2f} %"
            )
        poste.step(dt)
        move = regulateur.cycle(poste.voltage, poste.tap, regulation, auto, tap_up, tap_down, dt)
        if move:
            origine = "automatique" if auto else "commande manuelle"
            print(f"-> Prise {poste.tap} -> {poste.tap + move} ({origine})")
            poste.tap = clamp(poste.tap + move, TAP_MIN, TAP_MAX)
        voltage = poste.voltage

        # ---------- 3. ÉCRIRE ----------
        await server.async_setValues(
            DEVICE_ID, FC_IR, 0, [round(voltage), poste.tap, round(poste.current), int(poste.hour * 60)]
        )
        await server.async_setValues(
            DEVICE_ID,
            FC_DI,
            0,
            [
                voltage < regulateur.low,
                voltage > regulateur.high,
                poste.tap in (TAP_MIN, TAP_MAX),
                regulateur.reject_s > 0,
            ],
        )
        # Consigne refusée : on remet en mémoire les valeurs réellement appliquées
        if [setpoint, deadband] != [regulateur.setpoint, regulateur.deadband]:
            await server.async_setValues(DEVICE_ID, FC_HR, 0, [regulateur.setpoint, regulateur.deadband])
        # Les boutons sont des impulsions : l'automate les remet à 0 après lecture
        if tap_up or tap_down:
            await server.async_setValues(DEVICE_ID, FC_CO, CO_TAP_UP, [False, False])

        if now - last_print >= 1.0:
            last_print = now
            h = int(poste.hour)
            print(
                f"{h:02d}:{int((poste.hour - h) * 60):02d} | U = {voltage:5.0f} V "
                f"(seuils {regulateur.low:.0f} à {regulateur.high:.0f}) | prise {poste.tap:2d} | "
                f"charge {poste.current:4.0f} A | {'AUTO' if auto else 'MANUEL'}"
                f"{'' if regulation else ' | REGLEUR ARRETE'}"
            )

        await asyncio.sleep(max(0.0, CYCLE_S - (time.monotonic() - now)))


async def main(host, port):
    server = ModbusTcpServer(build_device(), address=(host, port))
    await server.serve_forever(background=True)
    print(f"Automate démarré : Modbus TCP sur {host}:{port}, unit id {DEVICE_ID} (Ctrl+C pour arrêter)")
    try:
        await scan(server)
    finally:
        await server.shutdown()
        print("Automate arrêté.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Automate simulé : régulation de tension HTB/HTA (Modbus TCP).")
    parser.add_argument("--host", default=HOST, help=f"adresse d'écoute (défaut {HOST})")
    parser.add_argument("--port", type=int, default=PORT, help=f"port Modbus TCP (défaut {PORT})")
    args = parser.parse_args()
    try:
        asyncio.run(main(args.host, args.port))
    except KeyboardInterrupt:
        pass
