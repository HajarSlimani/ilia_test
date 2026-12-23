"""Deux sorties autorisées pour le modèle, selon le guide de la brique 4."""
import json
from jsonschema import Draft202012Validator
from .outils import FICHES_OUTILS

# Une variante par outil lie son nom à ses propres arguments.
FORMULAIRE_OUTIL = [
    {
        "type": "object",
        "properties": {
            "type": {"const": "outil"},
            "nom": {"const": fiche["name"]},
            "args": fiche["parameters"],
        },
        "required": ["type", "nom", "args"],
        "additionalProperties": False,
    }
    for fiche in FICHES_OUTILS
]

FORMULAIRE_REPONSE = {
    "type": "object",
    "properties": {
        "type": {"const": "reponse"},
        "texte": {"type": "string", "minLength": 1},
        "sources": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["type", "texte", "sources"],
    "additionalProperties": False,
}

SCHEMA_AGENT = {"oneOf": [*FORMULAIRE_OUTIL, FORMULAIRE_REPONSE]}
_VALIDATEUR = Draft202012Validator(SCHEMA_AGENT)


def _objet_unique(paires):
    objet = dict(paires)
    if len(objet) != len(paires):
        raise ValueError("Clé JSON répétée")
    return objet


def parser_sortie(sortie):
    """Valider localement même si le serveur impose déjà le schéma."""
    if isinstance(sortie, str):
        sortie = json.loads(sortie, object_pairs_hook=_objet_unique)
    if not _VALIDATEUR.is_valid(sortie):
        raise ValueError("Format de sortie invalide")
    if sortie["type"] == "reponse" and not sortie["texte"].strip():
        raise ValueError("Réponse vide")
    return sortie
