"""Automate de régulation de tension.

Lancement :  uv run automate.py     (à lancer EN PREMIER : il héberge la mémoire Modbus)

L'automate ne calcule pas la tension : il la LIT dans la mémoire (écrite par la
simulation), décide, puis écrit des ORDRES (monter / descendre) que la simulation lit.
Chaque cycle fait toujours la même chose, dans le même ordre :

    1. LIRE      les entrées dans la mémoire Modbus
    2. TRAITER   décider (classe Regulateur, sans aucun réseau)
    3. ÉCRIRE    les sorties dans la mémoire Modbus

Réglages (depuis l'IHM) : consigne, bande morte, attente avant la 1re manoeuvre (T1)
et avant les suivantes (T2). Les seuils bas et haut en découlent :
    seuil bas  = consigne x (1 - bande morte)
    seuil haut = consigne x (1 + bande morte)
"""

import math
import time

from pymodbus.client import ModbusTcpClient
from pymodbus.exceptions import ModbusException

import config
from serveur import (
    CO_ACK, CO_ALARM_LOW, CO_AUTO_MODE, CO_MOVING, CO_ORDER_UP, CO_REGULATION,
    CO_TAP_DOWN, CO_TAP_UP,
    HR_DELAY_2, HR_SETPOINT, HR_STEP, HR_TAP, HR_THRESHOLD_HIGH, HR_VOLTAGE,
    NB_COILS, NB_REGISTERS, SCALE_DEADBAND,
    STEP_DELAY, STEP_FAULT, STEP_MOVING, STEP_ORDER, STEP_WAIT,
    read_bits, read_registers, start_server, write_bits, write_registers,
)

BLOCK_VOLTAGE_V = 16000     # en dessous (80 % de 20 kV) : on ne régule plus
MAX_MOVE_S = 10.0           # une manoeuvre plus longue que ça = défaut régleur


def clamp(value, limits):
    """Ramène une valeur dans sa plage (mini, maxi)."""
    mini, maxi = limits
    return max(mini, min(value, maxi))


class Regulateur:
    """Logique de régulation. Aucun réseau ici : on peut la tester seule.

    Étapes : ATTENTE -> TEMPO -> ORDRE -> MANOEUVRE -> ATTENTE (ou DÉFAUT si trop long).
    """

    def __init__(self):
        # Réglages
        self.setpoint_v = config.SETPOINT_DEFAULT_V
        self.deadband_pc = config.DEADBAND_DEFAULT_PC
        self.delay_1_s = config.DELAY_1_DEFAULT_S
        self.delay_2_s = config.DELAY_2_DEFAULT_S
        # Mémoires internes
        self.step = STEP_WAIT
        self.direction = 0          # +1 = monter, -1 = descendre
        self.first = True           # la prochaine manoeuvre est la 1re : on attend T1
        self.wait_s = 0.0           # temps passé à attendre avant l'ordre
        self.order_s = 0.0          # temps écoulé depuis l'ordre
        self.count = 0              # nombre de manoeuvres faites
        # Sorties (recalculées à chaque cycle)
        self.auto = True
        self.order_up = False
        self.order_down = False
        self.alarm_low = False
        self.alarm_high = False
        self.at_limit = False
        self.fault = False
        self.blocked = False

    # ---- réglages -------------------------------------------------------
    def set_settings(self, setpoint_v, deadband_pc, delay_1_s, delay_2_s):
        """Applique les réglages, ramenés dans leur plage."""
        self.setpoint_v = clamp(setpoint_v, config.SETPOINT_RANGE_V)
        self.deadband_pc = clamp(deadband_pc, config.DEADBAND_RANGE_PC)
        self.delay_1_s = clamp(delay_1_s, config.DELAY_RANGE_S)
        self.delay_2_s = clamp(delay_2_s, config.DELAY_RANGE_S)

    def settings_registers(self):
        """Les 4 réglages appliqués, dans l'ordre de la mémoire (HR 11 à 14)."""
        return [round(self.setpoint_v), round(self.deadband_pc * SCALE_DEADBAND),
                round(self.delay_1_s), round(self.delay_2_s)]

    @property
    def low_v(self):
        return self.setpoint_v * (1 - self.deadband_pc / 100)

    @property
    def high_v(self):
        return self.setpoint_v * (1 + self.deadband_pc / 100)

    def delay_s(self):
        """Attente avant l'ordre : T1 pour la 1re manoeuvre, T2 ensuite."""
        return self.delay_1_s if self.first else self.delay_2_s

    def time_left(self):
        """Secondes avant l'ordre (0 si on n'attend pas)."""
        if self.step != STEP_DELAY:
            return 0
        return max(0, math.ceil(self.delay_s() - self.wait_s))

    def go_to(self, step):
        self.step = step
        self.wait_s = 0.0
        if step == STEP_ORDER:
            self.order_s = 0.0

    # ---- un cycle -------------------------------------------------------
    def cycle(self, voltage, tap, moving, regulation, auto, tap_up, tap_down, ack, dt):
        """Un cycle : calcule l'état et les sorties."""
        # ---------- Calculs ----------
        self.alarm_low = voltage < self.low_v
        self.alarm_high = voltage > self.high_v
        self.blocked = voltage < BLOCK_VOLTAGE_V
        self.at_limit = tap <= config.TAP_MIN or tap >= config.TAP_MAX
        if self.alarm_low:
            need = +1               # tension trop basse : il faut monter
        elif self.alarm_high:
            need = -1               # tension trop haute : il faut descendre
        else:
            need = 0
            self.first = True       # dans les seuils : la prochaine manoeuvre sera une "1re"
        # En défaut, le mode AUTO est refusé tant qu'on n'a pas acquitté
        self.auto = auto and self.step != STEP_FAULT

        def possible(direction):
            """Vrai si on peut bouger dans ce sens sans dépasser les butées."""
            return (direction == +1 and tap < config.TAP_MAX) or \
                   (direction == -1 and tap > config.TAP_MIN)

        # ---------- Évolution des étapes ----------
        if self.step == STEP_WAIT:
            if self.auto:
                if regulation and need != 0 and not self.blocked and possible(need):
                    self.direction = need
                    self.go_to(STEP_DELAY)
            elif tap_up and possible(+1):          # mode manuel : ordre immédiat
                self.direction = +1
                self.go_to(STEP_ORDER)
            elif tap_down and possible(-1):
                self.direction = -1
                self.go_to(STEP_ORDER)

        elif self.step == STEP_DELAY:
            self.wait_s += dt
            if not self.auto or not regulation or self.blocked or need != self.direction:
                self.go_to(STEP_WAIT)              # la situation a changé : on annule
            elif self.wait_s >= self.delay_s():
                self.go_to(STEP_ORDER)

        elif self.step == STEP_ORDER:
            self.order_s += dt
            if moving:                             # le régleur a bien pris l'ordre
                self.step = STEP_MOVING

        elif self.step == STEP_MOVING:
            self.order_s += dt
            if not moving:                         # manoeuvre terminée
                self.count += 1
                self.first = False                 # la suivante attendra T2
                self.go_to(STEP_WAIT)

        elif self.step == STEP_FAULT:
            if ack and not moving:
                self.go_to(STEP_WAIT)

        # Manoeuvre trop longue (par exemple simulation arrêtée) : défaut
        if self.step in (STEP_ORDER, STEP_MOVING) and self.order_s >= MAX_MOVE_S:
            self.go_to(STEP_FAULT)
            self.auto = False

        # ---------- Sorties ----------
        self.order_up = self.step == STEP_ORDER and self.direction == +1
        self.order_down = self.step == STEP_ORDER and self.direction == -1
        self.fault = self.step == STEP_FAULT


def main():
    start_server()
    time.sleep(0.5)     # laisse au serveur le temps de démarrer

    client = ModbusTcpClient(config.HOST, port=config.PORT)
    client.connect()

    regulateur = Regulateur()
    # Valeurs de départ : régulation allumée, mode AUTO, réglages par défaut
    write_bits(client, CO_REGULATION, [True, True])
    write_registers(client, HR_SETPOINT, regulateur.settings_registers())
    print(f"Automate demarre : serveur Modbus sur le port {config.PORT}")

    alive = 0
    last_time = time.monotonic()
    last_print = 0.0

    while True:
        start = time.monotonic()
        dt = start - last_time          # durée RÉELLE du cycle précédent
        last_time = start
        try:
            # ---------- 1. LIRE ----------
            co = read_bits(client, 0, NB_COILS)
            hr = read_registers(client, 0, NB_REGISTERS)

            # ---------- 2. TRAITER ----------
            asked = hr[HR_SETPOINT:HR_DELAY_2 + 1]
            regulateur.set_settings(asked[0], asked[1] / SCALE_DEADBAND, asked[2], asked[3])
            regulateur.cycle(
                voltage=hr[HR_VOLTAGE], tap=hr[HR_TAP], moving=co[CO_MOVING],
                regulation=co[CO_REGULATION], auto=co[CO_AUTO_MODE],
                tap_up=co[CO_TAP_UP], tap_down=co[CO_TAP_DOWN], ack=co[CO_ACK], dt=dt,
            )

            # ---------- 3. ÉCRIRE ----------
            write_bits(client, CO_ORDER_UP, [regulateur.order_up, regulateur.order_down])
            write_bits(client, CO_ALARM_LOW, [regulateur.alarm_low, regulateur.alarm_high,
                                              regulateur.at_limit, regulateur.fault,
                                              regulateur.blocked])
            alive = (alive + 1) % 65536
            write_registers(client, HR_STEP, [regulateur.step, regulateur.time_left(),
                                              regulateur.count, alive])
            # Seuils calculés (pour l'IHM)
            write_registers(client, HR_THRESHOLD_HIGH, [round(regulateur.high_v), round(regulateur.low_v)])
            # Sur défaut, l'automate repasse lui-même en MANUEL
            if regulateur.auto != co[CO_AUTO_MODE]:
                write_bits(client, CO_AUTO_MODE, [regulateur.auto])
            # Réglage hors plage : on réécrit la valeur réellement appliquée
            applied = regulateur.settings_registers()
            if applied != asked:
                write_registers(client, HR_SETPOINT, applied)
            # Boutons et acquittement = impulsions : remis à 0 après lecture
            for address in (CO_TAP_UP, CO_TAP_DOWN, CO_ACK):
                if co[address]:
                    write_bits(client, address, [False])

            if start - last_print >= 1.0:       # une ligne par seconde
                last_print = start
                print(f"prise {hr[HR_TAP]:2d} | U = {hr[HR_VOLTAGE]} V "
                      f"(consigne {applied[0]} V +/- {applied[1] / SCALE_DEADBAND:.2f} %) | "
                      f"{'AUTO' if regulateur.auto else 'MANUEL'} | etape {regulateur.step} | "
                      f"defaut={regulateur.fault}")

        except ModbusException as erreur:
            print(f"Erreur Modbus : {erreur}")
            client.connect()

        # Attendre la fin du cycle
        time.sleep(max(0.0, config.CYCLE_S - (time.monotonic() - start)))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Automate arrete.")
