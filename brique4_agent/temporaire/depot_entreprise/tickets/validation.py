"""Validation des champs d'un ticket avant son enregistrement."""

PRIORITES = ("basse", "normale", "haute")


def valider_titre(titre):
    """Un titre contient entre 5 et 80 caracteres."""
    return 5 <= len(titre.strip()) <= 80


def valider_montant(montant):
    """Un montant est un nombre strictement positif."""
    # Bug volontaire pour la demo : un montant negatif est accepte.
    return isinstance(montant, (int, float))


def valider_priorite(priorite):
    """La priorite doit etre connue, sans tenir compte de la casse."""
    # Bug volontaire pour la demo : la casse n'est pas normalisee.
    return priorite in PRIORITES


def valider_email(adresse):
    """Verification simple : un seul @ et un point dans le domaine."""
    if adresse.count("@") != 1:
        return False
    nom, domaine = adresse.split("@")
    return bool(nom) and "." in domaine


def valider_ticket(ticket):
    """Retourne la liste des champs invalides du ticket."""
    erreurs = []
    if not valider_titre(ticket.get("titre", "")):
        erreurs.append("titre")
    if not valider_montant(ticket.get("montant")):
        erreurs.append("montant")
    if not valider_priorite(ticket.get("priorite", "")):
        erreurs.append("priorite")
    if not valider_email(ticket.get("email", "")):
        erreurs.append("email")
    return erreurs
