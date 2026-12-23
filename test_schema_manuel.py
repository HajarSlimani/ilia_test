from brique4_agent.schemas_json import parser_sortie

# Test 1 : JSON valide
valide = {
    "type": "outil",
    "nom": "lire_fichier",
    "args": {
        "chemin": "tickets/validation.py"
    }
}

print("Test 1")
print(parser_sortie(valide))

# Test 2 : outil inconnu
invalide = {
    "type": "outil",
    "nom": "supprimer_fichier",
    "args": {}
}

print("Test 2")

try:
    parser_sortie(invalide)
    print("ECHEC : outil accepté")
except ValueError:
    print("SUCCES : outil inconnu rejeté")