"""Simulation du poste : réseau HTB, charge, transformateur et régleur en charge.

Lancement :  uv run Simulation.py     (après avoir lancé l'automate)

Ce programme est un CLIENT Modbus. À chaque cycle :
    1. LIRE      les ordres de l'automate, le mode (vie réelle / curseurs), le jour, les curseurs
    2. TRAITER   faire vivre le poste : heure, charge, régleur, tension
    3. ÉCRIRE    la tension, la prise, le courant... dans la mémoire de l'automate

Deux modes (coil CO_LIVE) :
    vie réelle : U_HTB, la charge et la température suivent la journée et la saison
    curseurs   : U_HTB et la charge viennent des curseurs de l'IHM ; l'horloge s'arrête

Le modèle (courbe de charge, formule de la tension) est en haut du fichier : on peut
l'importer ailleurs sans rien lancer, car le réseau est dans main().
"""

import math
import random
import time

from pymodbus.client import ModbusTcpClient
from pymodbus.exceptions import ModbusException

import config
from serveur import (
    CO_LIVE, CO_MOVING, CO_ORDER_DOWN, CO_ORDER_UP, HR_CURRENT, HR_DAY, HR_HTB, HR_TARGET_TAP,
    HR_VOLTAGE, NB_COILS, NB_REGISTERS, SCALE_HTB, SCALE_TEMPERATURE,
    read_bits, read_registers, write_bits, write_registers,
)

# ---------------------------------------------------------------------------
# Le modèle (aucun réseau ici)
# ---------------------------------------------------------------------------
I_MAX = 950.0           # courant de pointe en hiver (A)
U_NOMINAL = 20.0        # tension aval nominale (kV)
U_HTB_NOMINAL = 63.0    # tension amont nominale (kV)
TAP_NEUTRAL = 9         # prise neutre
TAP_STEP = 0.0125       # effet d'une prise (1,25 %)
DROP_PER_AMP = 0.001    # chute de tension en charge (kV par A)
MOVE_S = 5.0            # durée d'une manoeuvre du régleur (s)

HOURS_PER_SECOND = 0.1  # temps accéléré : 1 s réelle = 6 min simulées (1 journée = 4 min)
DAYS_PER_DAY = 15       # le calendrier avance de 15 jours par journée simulée
START_HOUR = 6.0
START_DAY = 15          # 15 janvier : plein hiver
START_TAP = 9

# Courbe de charge type d'une journée, heure par heure (de 0 h à 23 h), en part de la pointe :
# creux de nuit vers 4 h, pointe du matin, plateau de la journée, pointe du soir à 19 h.
DAILY_PROFILE = [0.55, 0.50, 0.47, 0.45, 0.45, 0.48, 0.58, 0.75, 0.85, 0.85, 0.82, 0.82,
                 0.85, 0.82, 0.78, 0.76, 0.78, 0.88, 0.98, 1.00, 0.95, 0.85, 0.72, 0.62]


def load_share(hour):
    """Part de la pointe (0 à 1) : ligne droite entre deux valeurs du tableau."""
    h = int(hour) % 24
    fraction = hour - int(hour)
    return DAILY_PROFILE[h] + (DAILY_PROFILE[(h + 1) % 24] - DAILY_PROFILE[h]) * fraction


def winter_factor(day):
    """+1 à la mi-janvier, -1 à la mi-juillet (variation en cosinus)."""
    return math.cos(2 * math.pi * (day - 15) / 365)


def season(day):
    """Facteur de saison de la charge : 1 en hiver (chauffage), 0,6 en été."""
    return 0.6 + 0.2 * (1 + winter_factor(day))


def u_hta(u_htb, tap, current):
    """Tension du jeu de barres HTA (kV) : rapport de transformation moins chute en charge."""
    no_load = U_NOMINAL * (u_htb / U_HTB_NOMINAL) * (1 + TAP_STEP * (tap - TAP_NEUTRAL))
    return max(0.0, no_load - DROP_PER_AMP * current)     # jamais négative


class Regleur:
    """Régleur en charge : reçoit un ordre, met 5 s à changer de prise."""

    def __init__(self, tap):
        self.tap = tap
        self.moving = False
        self.direction = 0      # +1 = monter, -1 = descendre
        self.chrono = 0.0       # temps écoulé depuis le début de la manoeuvre

    def target(self):
        """Prise visée pendant une manoeuvre, 0 au repos (pour animer le sélecteur de l'IHM)."""
        return self.tap + self.direction if self.moving else 0

    def cycle(self, order_up, order_down, dt):
        if not self.moving:
            # Un nouvel ordre n'est pris que si le régleur est au repos et pas en butée
            if order_up and self.tap < config.TAP_MAX:
                self.direction = +1
            elif order_down and self.tap > config.TAP_MIN:
                self.direction = -1
            else:
                return
            self.moving = True
            self.chrono = 0.0
        else:
            self.chrono += dt
            if self.chrono >= MOVE_S:           # fin : la prise change d'un coup
                self.tap += self.direction
                self.moving = False


class VieReelle:
    """Fait varier U_HTB, la charge et la température comme dans la vraie vie.

    Deux cycles se superposent : le jour (courbe de charge type, avec ses pointes du
    matin et du soir) et l'année (charge forte en hiver à cause du chauffage électrique,
    faible en été). Un petit aléa lent (marche aléatoire) rend chaque journée différente.
    """

    def __init__(self, hour=START_HOUR, day=START_DAY):
        self.hour = hour            # heure simulée (0 à 24)
        self.day = day              # jour de l'année (1 à 365)
        self.noise_htb = 0.0        # aléas lents, entre -1 et +1
        self.noise_load = 0.0
        self.u_htb = U_HTB_NOMINAL
        self.current = 500.0
        self.temperature = 10.0
        self.cycle(0)

    def cycle(self, dt):
        # Le temps avance : une journée de plus tous les 24 h simulées
        self.hour += dt * HOURS_PER_SECOND
        if self.hour >= 24:
            self.hour -= 24
            self.day = (self.day - 1 + DAYS_PER_DAY) % 365 + 1
        # Les aléas se promènent lentement entre -1 et +1
        self.noise_htb = max(-1.0, min(1.0, self.noise_htb + random.uniform(-1, 1) * 0.05 * dt))
        self.noise_load = max(-1.0, min(1.0, self.noise_load + random.uniform(-1, 1) * 0.05 * dt))
        share = load_share(self.hour)
        winter = winter_factor(self.day)
        self.current = max(100.0, I_MAX * share * season(self.day) + 50 * self.noise_load)
        # U_HTB : plus haute la nuit, plus basse aux heures de pointe (environ 61 à 64 kV)
        self.u_htb = U_HTB_NOMINAL + 1.0 - 2.0 * share + 1.0 * self.noise_htb
        # Température : 12 degrés en moyenne, -9 en hiver, +9 en été, +4 à 15 h et -4 à 3 h
        self.temperature = 12 - 9 * winter + 4 * math.cos(2 * math.pi * (self.hour - 15) / 24)


# ---------------------------------------------------------------------------
# Le programme : client Modbus
# ---------------------------------------------------------------------------
def main():
    client = ModbusTcpClient(config.HOST, port=config.PORT)
    client.connect()

    regleur = Regleur(START_TAP)
    vie = VieReelle()
    # Valeurs de départ : vie réelle en marche, calendrier au jour de départ
    write_bits(client, CO_LIVE, [True])
    write_registers(client, HR_DAY, [START_DAY])
    print(f"Simulation demarree : connectee a l'automate sur le port {config.PORT}")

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
            live = co[CO_LIVE]
            vie.day = max(1, min(365, hr[HR_DAY]))      # le jour est dans la mémoire : l'IHM peut le changer

            # ---------- 2. TRAITER ----------
            if live:
                day_before = vie.day
                vie.cycle(dt)
                u_htb, current = vie.u_htb, vie.current
            else:                           # mode curseurs : U_HTB et charge viennent de l'IHM
                day_before = vie.day
                u_htb, current = hr[HR_HTB] / SCALE_HTB, hr[HR_CURRENT]
            regleur.cycle(co[CO_ORDER_UP], co[CO_ORDER_DOWN], dt)
            voltage_kv = u_hta(u_htb, regleur.tap, current)

            # ---------- 3. ÉCRIRE ----------
            write_registers(client, HR_VOLTAGE, [round(voltage_kv * 1000), regleur.tap])
            write_registers(client, HR_TARGET_TAP, [regleur.target()])
            write_bits(client, CO_MOVING, [regleur.moving])
            if live:                        # en mode curseurs, ce sont les curseurs qui écrivent
                write_registers(client, HR_CURRENT, [round(current), int(vie.hour * 60)])
                write_registers(client, HR_HTB, [round(u_htb * SCALE_HTB),
                                                 round(vie.temperature * SCALE_TEMPERATURE) % 65536])
                if vie.day != day_before:   # nouvelle journée : on n'écrit le jour que s'il a changé
                    write_registers(client, HR_DAY, [vie.day])

            if start - last_print >= 1.0:   # une ligne par seconde
                last_print = start
                print(f"{int(vie.hour):02d} h jour {vie.day:3d} | "
                      f"{'VIE REELLE' if live else 'CURSEURS'} | HTB {u_htb:5.2f} kV | "
                      f"charge {current:4.0f} A | prise {regleur.tap:2d} | U = {voltage_kv * 1000:.0f} V"
                      f"{' | MANOEUVRE' if regleur.moving else ''}")

        except ModbusException as erreur:
            print(f"Erreur Modbus : {erreur}")
            client.connect()

        # Attendre la fin du cycle
        time.sleep(max(0.0, config.CYCLE_S - (time.monotonic() - start)))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Simulation arretee.")
