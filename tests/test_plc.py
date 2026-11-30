"""Tests de l'automate simulé, sans réseau : on teste le procédé et la logique seuls."""

from plc.server import (
    DELAY_S,
    SETPOINT_DEFAULT_V,
    TAP_MAX,
    Poste,
    Regulateur,
)

DT = 0.2


def test_tension_en_prise_neutre_a_vide():
    poste = Poste(tap=9)
    poste.current = 0
    assert poste.voltage == 20000


def test_une_prise_vaut_1_25_pourcent():
    poste = Poste(tap=17)
    poste.current = 0
    assert poste.voltage == 22000  # 8 prises au-dessus du neutre : +10 %


def test_la_charge_fait_baisser_la_tension():
    poste = Poste(tap=9)
    poste.current = 500
    assert poste.voltage == 19500  # 1 V de chute par ampère


def test_inertie_de_la_charge():
    poste = Poste(hour=4.0)
    poste.current = 0
    poste.step(DT)
    assert 0 < poste.current < poste.target_current()


def test_consigne_hors_plage_refusee():
    reg = Regulateur()
    assert reg.set_settings(30000, 100) is False
    assert reg.setpoint == SETPOINT_DEFAULT_V  # l'ancienne valeur est gardée
    assert reg.reject_s > 0  # le voyant s'allume


def test_bande_morte_trop_etroite_refusee():
    reg = Regulateur()
    assert reg.set_settings(SETPOINT_DEFAULT_V, 10) is False
    assert reg.deadband == 100


def test_consigne_dans_la_plage_acceptee():
    reg = Regulateur()
    assert reg.set_settings(21000, 150) is True
    assert (reg.setpoint, reg.deadband) == (21000, 150)


def test_tension_basse_monte_la_prise_apres_la_temporisation():
    reg = Regulateur()
    moves = [reg.cycle(19000, 9, True, True, False, False, DT) for _ in range(int(DELAY_S / DT) + 1)]
    assert moves[0] == 0  # pas tout de suite
    assert +1 in moves  # mais après environ DELAY_S
    assert moves.index(+1) >= int(DELAY_S / DT) - 1


def test_tension_haute_descend_la_prise():
    reg = Regulateur()
    moves = [reg.cycle(21500, 9, True, True, False, False, DT) for _ in range(int(DELAY_S / DT) + 1)]
    assert -1 in moves


def test_pas_de_mouvement_en_butee():
    reg = Regulateur()
    moves = [reg.cycle(19000, TAP_MAX, True, True, False, False, DT) for _ in range(50)]
    assert set(moves) == {0}


def test_regleur_arrete():
    reg = Regulateur()
    moves = [reg.cycle(19000, 9, False, True, False, False, DT) for _ in range(50)]
    assert set(moves) == {0}


def test_mode_manuel_impulsions():
    reg = Regulateur()
    assert reg.cycle(20500, 9, True, False, True, False, DT) == +1
    assert reg.cycle(20500, 9, True, False, False, True, DT) == -1
    assert reg.cycle(20500, 9, True, False, False, False, DT) == 0
