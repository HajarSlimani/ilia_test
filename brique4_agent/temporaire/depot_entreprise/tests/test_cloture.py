import pytest

from tickets.cloture import cloturer_ticket, rouvrir_ticket


def test_cloture_si_tous_les_tests_passent():
    ticket = {"etat": "ouvert", "tests": [True, True]}
    assert cloturer_ticket(ticket) is True
    assert ticket["etat"] == "cloture"


def test_reste_ouvert_si_un_test_echoue():
    ticket = {"etat": "ouvert", "tests": [True, False]}
    assert cloturer_ticket(ticket) is False
    assert ticket["etat"] == "ouvert"


def test_reouverture_exige_un_motif():
    with pytest.raises(ValueError):
        rouvrir_ticket({"etat": "cloture"}, "  ")
