"""Scénarios d'attaque rejoués automatiquement contre un vrai automate (port 5021).

On démarre plc/server.py dans un thread, puis un client Modbus quelconque joue
le rôle de l'intrus. Chaque test vérifie ce que l'attaque obtient réellement.
"""

import asyncio
import threading
import time

import pytest
from pymodbus.client import ModbusTcpClient

from cli.modbus_audit import check_target
from plc import server

PORT = 5021


@pytest.fixture(scope="module")
def intrus():
    """Lance l'automate une fois pour tous les tests, et renvoie un client « intrus »."""
    threading.Thread(target=lambda: asyncio.run(server.main("127.0.0.1", PORT)), daemon=True).start()
    client = ModbusTcpClient("127.0.0.1", port=PORT)
    for _ in range(50):  # on attend que l'automate soit prêt
        if client.connect():
            break
        time.sleep(0.1)
    time.sleep(0.5)
    yield client
    client.close()


def lire_ir(client):
    return client.read_input_registers(0, count=4, device_id=1).registers


def test_reconnaissance_sans_documentation(intrus):
    """Scénario 1 : l'intrus retrouve la carte mémoire en sondant les adresses."""
    co = [a for a in range(20) if not intrus.read_coils(a, count=1, device_id=1).isError()]
    hr = [a for a in range(20) if not intrus.read_holding_registers(a, count=1, device_id=1).isError()]
    ir = [a for a in range(20) if not intrus.read_input_registers(a, count=1, device_id=1).isError()]
    assert hr == [0, 1]
    assert ir == [0, 1, 2, 3]
    # Les bits sont rangés par paquets de 16 : les coils 0 à 15 répondent, même si seuls 0 à 3 servent
    assert co == list(range(16))


def test_espionnage_lecture_libre(intrus):
    """Scénario 2 : n'importe quel client lit la tension, la prise et la charge."""
    tension, prise, charge, _ = lire_ir(intrus)
    assert 15000 < tension < 25000
    assert 1 <= prise <= 17
    assert charge > 0


def test_forcer_les_prises_en_manuel(intrus):
    """Scénario 3 : passage en manuel puis descente forcée de la prise."""
    intrus.write_coil(server.CO_AUTO, False, device_id=1)
    prise_avant = lire_ir(intrus)[1]
    for _ in range(3):
        intrus.write_coil(server.CO_TAP_DOWN, True, device_id=1)
        time.sleep(0.5)
    prise_apres = lire_ir(intrus)[1]
    assert prise_apres == max(1, prise_avant - 3)  # l'automate a obéi sans rien vérifier
    intrus.write_coil(server.CO_AUTO, True, device_id=1)  # remise en état


def test_consigne_dans_la_plage_acceptee(intrus):
    """Scénario 4 : une consigne extrême mais autorisée (22 kV) est appliquée."""
    intrus.write_register(server.HR_SETPOINT, 22000, device_id=1)
    time.sleep(0.5)
    assert intrus.read_holding_registers(0, count=1, device_id=1).registers[0] == 22000
    intrus.write_register(server.HR_SETPOINT, 20500, device_id=1)  # remise en état
    time.sleep(0.5)


def test_consigne_hors_plage_refusee(intrus):
    """Scénario 5 (contre-mesure) : 30 kV est accepté par le protocole mais refusé par l'automate."""
    reponse = intrus.write_register(server.HR_SETPOINT, 30000, device_id=1)
    assert not reponse.isError()  # le protocole ne protège rien
    time.sleep(0.5)
    assert intrus.read_holding_registers(0, count=1, device_id=1).registers[0] == 20500
    assert intrus.read_discrete_inputs(server.DI_REJECTED, count=1, device_id=1).bits[0] is True


def test_mesures_non_falsifiables(intrus):
    """Les mesures (IR) n'ont pas de fonction d'écriture : écrire l'adresse 0 touche HR 0, pas IR 0."""
    intrus.write_register(0, 21000, device_id=1)
    time.sleep(0.5)
    assert lire_ir(intrus)[0] != 21000
    intrus.write_register(0, 20500, device_id=1)


def test_arret_du_regleur(intrus):
    """Scénario 6 : l'intrus arrête le régleur ; même en manuel, plus aucune prise ne bouge."""
    intrus.write_coil(server.CO_REGULATION, False, device_id=1)
    intrus.write_coil(server.CO_AUTO, False, device_id=1)
    prise_avant = lire_ir(intrus)[1]
    intrus.write_coil(server.CO_TAP_UP, True, device_id=1)
    time.sleep(0.5)
    assert lire_ir(intrus)[1] == prise_avant
    intrus.write_coil(server.CO_REGULATION, True, device_id=1)  # remise en état
    intrus.write_coil(server.CO_AUTO, True, device_id=1)


def test_garde_fou_liste_blanche():
    """Le script d'audit refuse une cible hors liste blanche."""
    with pytest.raises(SystemExit):
        check_target("10.0.0.5", [])
    check_target("10.0.0.5", ["10.0.0.5"])  # autorisée explicitement : pas d'erreur
