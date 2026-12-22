"""Cloture des tickets du support."""


def tous_les_tests_passent(ticket):
    """Vrai si le ticket a au moins un test et qu'aucun n'echoue."""
    resultats = ticket.get("tests", [])
    return bool(resultats) and all(resultats)


def cloturer_ticket(ticket):
    """Cloture un ticket si tous ses tests passent.

    Regle de l'equipe : un ticket n'est cloture que si tous ses tests passent.
    """
    if ticket.get("etat") == "cloture":
        raise ValueError("ticket deja cloture")
    if not tous_les_tests_passent(ticket):
        return False
    ticket["etat"] = "cloture"
    return True


def rouvrir_ticket(ticket, motif):
    """Rouvre un ticket cloture, avec un motif obligatoire."""
    if not motif.strip():
        raise ValueError("motif obligatoire")
    ticket["etat"] = "ouvert"
    ticket.setdefault("motifs", []).append(motif)
    return ticket
