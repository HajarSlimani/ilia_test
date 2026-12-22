from tickets.validation import valider_email,valider_montant, valider_priorite, valider_titre


def test_titre_trop_court():
    assert valider_titre("bug") is False


def test_email_sans_domaine():
    assert valider_email("amal@local") is False


def test_montant_negatif():
    assert valider_montant(-50) is False


def test_priorite_en_majuscules():
    assert valider_priorite("HAUTE") is True
