"""Calculs de facturation."""

TAUX_TVA = 0.20


def montant_ttc(montant_ht, taux=TAUX_TVA):
    """Ajoute la TVA au montant hors taxe, arrondi au centime."""
    if montant_ht < 0:
        raise ValueError("montant negatif")
    return round(montant_ht * (1 + taux), 2)


def appliquer_remise(montant, pourcentage):
    """Applique une remise comprise entre 0 et 100 %."""
    if not 0 <= pourcentage <= 100:
        raise ValueError("remise hors limites")
    return round(montant * (1 - pourcentage / 100), 2)
