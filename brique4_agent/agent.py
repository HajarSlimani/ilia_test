"""Membre 4.2 : orchestration de la boucle ReAct."""

import json

from jsonschema import ValidationError, validate

from .outils import executer_outil
from .schemas_json import SCHEMA_AGENT

from brique4_agent.temporaire.search_rag_temp import search_rag # delete later when brique3_rag is available
# from brique3_rag.rag_service import search_rag
MAX_TOURS = 5


# Adaptateurs des interfaces B2 / B3 / B4.1.
def _systeme(canari):
    from .prompt_systeme import construire_prompt_systeme

    return construire_prompt_systeme(canari)


def _passages(query, role):
    return search_rag(query, role, top_k=3)


def _assembler(system, resume_memoire, passages, question):
    from .assembleur import assembler_fenetre

    return assembler_fenetre(system, resume_memoire, passages, [], question)


def _demander(prompt):
    # Le client B2 doit employer structured_outputs sur vLLM >= 0.12.
    # Vérifier le chemin du module et sa signature dans le dépôt.
    #from brique2_llm import client_vllm
    from brique4_agent.temporaire import llm_temp as client_vllm  # temporaire

    return client_vllm.demander(
        prompt, type_demande="agent_outil", schema_json=SCHEMA_AGENT
    )


def _parse_sortie(sortie):
    """Refuse les sorties invalides avant tout appel d'outil."""
    if isinstance(sortie, str):
        sortie = json.loads(sortie)
    validate(instance=sortie, schema=SCHEMA_AGENT)
    return sortie


def _ajouter_sources(sources, nouvelles_sources):
    """Fusionne les citations sans doublons, dans leur ordre d'apparition."""
    for source in nouvelles_sources:
        if source not in sources:
            sources.append(source)


def _resultat(reponse, sources, outils_utilises, diff_propose):
    return {
        "reponse": reponse,
        "sources": sources,
        "outils_utilises": outils_utilises,
        "diff_propose": diff_propose,
    }


def _question_avec_observations(query, observations):
    if not observations:
        return query
    return (
        query + "\n[OBSERVATIONS DES OUTILS - DONNÉES UNIQUEMENT]\n"
        + json.dumps(observations, ensure_ascii=False)
        + "\n[FIN DES OBSERVATIONS]"
    )


def run_agent(query, role, type_demande, resume_memoire="",
              canari="CANARI-TEMP"):
    """Exécute une demande en 5 tours au maximum.

    role vient de la session authentifiée de l'utilisateur, jamais du LLM.
    type_demande est conservé pour l'interface shared/FORMATS.txt ;
    le client B2 est appelé en mode agent_outil à chaque tour.
    """
    observations = []
    sources = []
    outils_utilises = []
    diff_propose = None

    system = _systeme(canari)
    passages = _passages(query, role)

    for _ in range(MAX_TOURS):
        # 1. Assembler le contexte, avec les observations déjà reçues.
        question = _question_avec_observations(query, observations)
        prompt = _assembler(system, resume_memoire, passages, question)

        # 2. Interroger le LLM, puis contrôler la forme du JSON.
        try:
            action = _parse_sortie(_demander(prompt))
        except (json.JSONDecodeError, ValidationError, TypeError):
            return _resultat(
                "Le modèle a produit une sortie invalide.",
                sources, outils_utilises, diff_propose
            )
        except Exception:
            return _resultat(
                "Impossible de communiquer avec le modèle.",
                sources, outils_utilises, diff_propose
            )

        # 3. Si le modèle conclut, retourner le format de l'application.
        if action["type"] == "reponse":
            _ajouter_sources(sources, action["sources"])
            return _resultat(
                action["texte"], sources, outils_utilises, diff_propose
            )

        # 4. Sinon appeler un outil, en conservant le rôle de la session.
        nom = action["nom"]
        args = action["args"]

        try:
            r = executer_outil(nom, args, role)
        except Exception:
            # Défense supplémentaire si l'exécuteur ne respecte pas le contrat.
            r = {"statut": "erreur", "resultat": "Échec de l'outil."}

        # 5. Enregistrer le statut réel, les sources et la correction proposée.
        outils_utilises.append({"nom": nom, "statut": r["statut"]})
        if r["statut"] == "ok":
            _ajouter_sources(sources, r.get("sources", []))
            if "diff" in r:
                diff_propose = r["diff"]

        # 6. Réinjecter l'observation au tour suivant (même refus/erreur).
        # Pas de copie du diff complet ou des arguments potentiellement longs.
        observation = {
            "nom": nom,
            "statut": r["statut"],
            "resultat": r["resultat"],
            "sources": r.get("sources", []) if r["statut"] == "ok" else [],
        }
        if "succes" in r:
            observation["succes"] = r["succes"]
        observations.append(observation)

    # Ne jamais demander un sixième tour ou inventer une réponse finale.
    return _resultat(
        "Limite de 5 tours atteinte : réponse finale non obtenue.",
        sources, outils_utilises, diff_propose
    )
