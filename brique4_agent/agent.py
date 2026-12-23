"""Orchestration ReAct d'ILIACode, membre 4.2."""
import json
import os
from html import escape
from importlib import import_module
from inspect import signature

from .assembleur import assembler_fenetre
from .outils import FICHES_OUTILS, executer_outil
from .prompt_systeme import construire_prompt_systeme
from .schemas_json import FORMULAIRE_REPONSE, SCHEMA_AGENT, parser_sortie

MAX_TOURS = 5
REFUS = "Je ne trouve pas dans le dépôt"


def demander(messages, *, type_demande, schema_json):
    """Point de raccordement avec la brique 2, chargé au premier appel."""
    chemin = os.getenv("ILIACODE_CLIENT_VLLM", "brique2_vllm.client_vllm")
    client_vllm = import_module(chemin)
    # Certains clients règlent ces valeurs directement via le profil B2.
    parametres = signature(client_vllm.demander).parameters
    options = {}
    if "temperature" in parametres:
        options["temperature"] = 0.1
    if "max_tokens" in parametres:
        options["max_tokens"] = 1024
    return client_vllm.demander(
        messages, type_demande=type_demande, schema_json=schema_json, **options
    )


def run_agent(query, role, type_demande, resume_memoire="", canari="CANARI-TEMP",
              *, passages=None, historique=None):
    """Le backend fournit le rôle et, éventuellement, les passages déjà autorisés.

    Le type initial appartient à la requête utilisateur. Pour chaque décision,
    le client B2 utilise le profil agent_outil (température 0,1).
    """
    # Les fiches restent fixes durant toute la boucle. Le canari reste à la fin.
    fiches = json.dumps(FICHES_OUTILS, ensure_ascii=False, separators=(",", ":"))
    system = (
        f"<outils>{fiches}</outils>\n"
        "Recopie dans sources les références exactes des passages ou observations.\n"
        + construire_prompt_systeme(canari)
    )
    observations = []
    outils_utilises = []
    sources = []
    diff_propose = None

    def terminer(texte):
        return {
            "reponse": texte,
            "sources": list(dict.fromkeys(sources)),
            "outils_utilises": outils_utilises,
            "diff_propose": diff_propose,
        }

    for tour in range(1, MAX_TOURS + 1):
        # 4.1 compte les tokens et ajoute chaque paire appel / observation.
        try:
            messages = assembler_fenetre(
                system=system, resume_memoire=resume_memoire,
                passages=passages or [], historique=historique or [],
                question=query, observations=observations,
            )
        except ValueError:
            return terminer("Contexte trop long ou mal structuré. Précise ta demande.")

        # Séance 6 : après quatre observations, imposer une conclusion.
        schema = FORMULAIRE_REPONSE if tour == MAX_TOURS else SCHEMA_AGENT
        try:
            brut = demander(messages, type_demande="agent_outil", schema_json=schema)
        except (TimeoutError, ConnectionError, OSError):
            return terminer("Le service de génération est indisponible.")
        try:
            action = parser_sortie(brut)
        except (ValueError, RecursionError):
            return terminer("Le modèle a renvoyé une réponse JSON invalide.")

        if canari and canari in json.dumps(action, ensure_ascii=False):
            return terminer(REFUS)

        if action["type"] == "reponse":
            # L'assembleur peut avoir retiré des passages pour respecter le budget.
            disponibles = set(sources)
            for p in passages or []:
                debut, fin = p["lignes"]
                ref = f"{p['source']}:{debut}-{fin}"
                if any(m["content"].startswith("[PASSAGES RAG AUTORISÉS]")
                       and f'source="{escape(ref)}"' in m["content"] for m in messages):
                    disponibles.add(ref)
            if not set(action["sources"]).issubset(disponibles):
                return terminer(REFUS)
            sources.extend(action["sources"])
            return terminer(action["texte"])

        if tour == MAX_TOURS:
            break  # Même un serveur ignorant le schéma ne lance pas un 5e outil.

        # Le rôle provient exclusivement de la session. Un refus est aussi
        # une observation que le modèle peut utiliser pour se corriger.
        nom = action["nom"]
        resultat = executer_outil(nom, action["args"], role)
        outils_utilises.append({"nom": nom, "statut": resultat["statut"]})
        observations.append({"appel": action, "observation": resultat})
        if resultat["statut"] == "ok":
            sources.extend(resultat.get("sources", []))
            if "diff" in resultat:
                diff_propose = resultat["diff"]

    return terminer("Limite de 5 tours atteinte sans réponse finale.")
