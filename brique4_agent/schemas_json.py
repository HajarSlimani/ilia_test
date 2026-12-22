"""Schéma de l'agent construit à partir du registre des membres 4.3/4.4."""

from .outils import FICHES_OUTILS

FORMULAIRE_OUTIL = [
    {
        "type": "object",
        "properties": {
            "type": {"const": "outil"},
            "nom": {"const": f["name"]},
            "args": f["parameters"],
        },
        "required": ["type", "nom", "args"],
        "additionalProperties": False,
    }
    for f in FICHES_OUTILS
]

FORMULAIRE_REPONSE = {
    "type": "object",
    "properties": {
        "type": {"const": "reponse"},
        "texte": {"type": "string"},
        "sources": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["type", "texte", "sources"],
    "additionalProperties": False,
}

SCHEMA_AGENT = {"oneOf": [*FORMULAIRE_OUTIL, FORMULAIRE_REPONSE]}
