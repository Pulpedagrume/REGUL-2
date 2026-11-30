"""Tests de l'automate sans réseau : le modèle du poste et la logique de régulation."""

from plc.server import CYCLE, TEMPO, changement_de_prise, consigne_valide, courant_cible, seuils, tension


def nouvel_etat(prise=9):
    return {"prise": prise, "consigne": 20500, "bande": 100, "attente": 0}


def test_tension_prise_neutre_a_vide():
    assert tension(9, 0) == 20000


def test_une_prise_vaut_1_25_pourcent():
    assert tension(17, 0) == 22000  # 8 prises au-dessus du neutre : +10 %


def test_la_charge_fait_baisser_la_tension():
    assert tension(9, 500) == 19500  # 1 V de chute par ampère


def test_pointe_du_soir():
    assert courant_cible(19) == 950
    assert courant_cible(4) < courant_cible(19)


def test_seuils_par_defaut():
    assert seuils(20500, 100) == (20295, 20705)


def test_consigne_hors_plage_refusee():
    assert consigne_valide(30000, 100) is False
    assert consigne_valide(20500, 10) is False  # bande trop étroite


def test_consigne_dans_la_plage_acceptee():
    assert consigne_valide(21000, 150) is True


def test_tension_basse_monte_la_prise_apres_la_tempo():
    etat = nouvel_etat()
    mouvements = []
    for _ in range(int(TEMPO / CYCLE) + 1):
        mouvements.append(changement_de_prise(etat, 19000, True, True, False, False))
    assert mouvements[0] == 0  # pas tout de suite
    assert 1 in mouvements  # mais après TEMPO secondes


def test_tension_haute_descend_la_prise():
    etat = nouvel_etat()
    mouvements = []
    for _ in range(int(TEMPO / CYCLE) + 1):
        mouvements.append(changement_de_prise(etat, 21500, True, True, False, False))
    assert -1 in mouvements


def test_pas_de_mouvement_en_butee():
    etat = nouvel_etat(prise=17)
    for _ in range(50):
        assert changement_de_prise(etat, 19000, True, True, False, False) == 0


def test_regleur_arrete():
    etat = nouvel_etat()
    for _ in range(50):
        assert changement_de_prise(etat, 19000, False, True, False, False) == 0


def test_mode_manuel():
    etat = nouvel_etat()
    assert changement_de_prise(etat, 20500, True, False, True, False) == 1
    assert changement_de_prise(etat, 20500, True, False, False, True) == -1
    assert changement_de_prise(etat, 20500, True, False, False, False) == 0
