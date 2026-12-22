# A implementer (Etudiant 4.1)
# Assemblage sous budget strict 8192 tokens dans l'ordre :
# 1. System Prompt fixe (regles + Canari — jamais modifie pour preserver le Cache KV)
# 2. Bloc [RESUME DE LA CONVERSATION] (~200-250 tokens, venant de memory_manager.py)
# 3. Passages RAG autorises (ChromaDB + BM25 + ACL)
# 4. 2 derniers echanges bruts + Nouvelle question + Observations d'outils

from functools import lru_cache
from transformers import AutoTokenizer
from html import escape
import json


# ==========================================
# 1. CONFIGURATION
# ==========================================

MAX_TOKENS = 8192
RESERVE_REPONSE = 1024
MAX_RESUME = 250
NB_ECHANGES = 2

MODELE = "Qwen/Qwen2.5-Coder-7B-Instruct"


# ==========================================
# 2. TOKENIZER
# ==========================================

@lru_cache(maxsize=1)
def obtenir_tokenizer():
    return AutoTokenizer.from_pretrained(MODELE)


def compter_tokens(texte):

    return len(
        obtenir_tokenizer().encode(
            texte,
            add_special_tokens=False
        )
    )


# ==========================================
# 3. NEUTRALISATION
# ==========================================

def neutraliser(texte):

    return (
        str(texte)
        .replace("<|", "< |")
        .replace("|>", "| >")
    )


def neutraliser_bloc(texte):

    return escape(
        neutraliser(texte),
        quote=False
    )


# ==========================================
# 4. PREPARATION DES PASSAGES RAG
# ==========================================

def formater_passages(passages):

    blocs = []

    for i, passage in enumerate(passages, start=1):

        debut, fin = passage["lignes"]

        source = escape(
            neutraliser(
                f"{passage['source']}:{debut}-{fin}"
            ),
            quote=True
        )

        contenu = neutraliser_bloc(passage["texte"])

        blocs.append(
            f'<passage numero="{i}" source="{source}">\n'
            f"{contenu}\n"
            f"</passage>"
        )

    return "\n\n".join(blocs)


# ==========================================
# 5. PREPARATION DES OBSERVATIONS
# ==========================================

def formater_observations(observations, nb_passages):

    messages = []

    for i, tour in enumerate(
        observations,
        start=nb_passages + 1
    ):

        appel = tour["appel"]
        observation = tour["observation"]

        # Transformer l'appel en JSON
        if isinstance(appel, dict):

            appel = json.dumps(
                appel,
                ensure_ascii=False
            )

        statut = neutraliser_bloc(
            observation["statut"]
        )

        resultat = neutraliser_bloc(
            observation["resultat"]
        )

        # Les sources sont facultatives
        sources = observation.get("sources", [])

        source = escape(
            neutraliser(", ".join(sources)),
            quote=True
        )

        # Message assistant : appel de l'outil
        messages.append({
            "role": "assistant",
            "content": neutraliser(appel)
        })

        # Message user : résultat de l'outil
        messages.append({
            "role": "user",
            "content": (
                f'<observation numero="{i}" '
                f'source="{source}">\n'
                f"Statut : {statut}\n"
                f"{resultat}\n"
                f"</observation>"
            )
        })

    return messages


# ==========================================
# 6. CONSTRUCTION DES MESSAGES
# ==========================================

def construire_messages(
    system,
    resume_memoire,
    passages,
    historique,
    question,
    observations=None
):

    # Zone 1 : prompt système
    messages = [
        {
            "role": "system",
            "content": system
        }
    ]

    blocs = []

    # Zone 2 : résumé mémoire
    if resume_memoire:

        blocs.append(
            "[RÉSUMÉ DE LA CONVERSATION]\n"
            + neutraliser(resume_memoire)
        )

    # Zone 3 : passages RAG autorisés
    if passages:

        blocs.append(
            "[PASSAGES RAG AUTORISÉS]\n"
            + formater_passages(passages)
        )

    # Regrouper le résumé et le RAG
    if blocs:

        messages.append({
            "role": "user",
            "content": "\n\n".join(blocs)
        })

    # Zone 4 : historique récent
    for message in historique:

        messages.append({
            "role": message["role"],
            "content": neutraliser(
                message["content"]
            )
        })

    # Zone 5 : nouvelle question
    messages.append({
        "role": "user",
        "content": (
            "<question>\n"
            + neutraliser_bloc(question)
            + "\n</question>"
        )
    })

    # Zone 6 : appels et observations
    messages.extend(
        formater_observations(
            observations or [],
            len(passages)
        )
    )

    return messages


# ==========================================
# 7. GABARIT CHATML AUTOMATIQUE
# ==========================================

def construire_gabarit(messages):

    return obtenir_tokenizer().apply_chat_template(
        messages,
        tokenize=False,
        add_generation_prompt=True
    )


# ==========================================
# 8. CALCUL DU BUDGET
# ==========================================

def calculer_budget(
    system,
    resume_memoire,
    passages,
    historique,
    question,
    observations=None
):

    observations = observations or []

    messages = construire_messages(
        system,
        resume_memoire,
        passages,
        historique,
        question,
        observations
    )

    # Comptage de la fenêtre complète avec ChatML
    gabarit = construire_gabarit(messages)

    entree = compter_tokens(gabarit)

    messages_observations = formater_observations(
        observations,
        len(passages)
    )

    # Comptage indicatif par zone
    return {

        "systeme": compter_tokens(system),

        "resume": compter_tokens(
            neutraliser(resume_memoire)
        ),

        "rag": compter_tokens(
            formater_passages(passages)
        ),

        "historique": sum(
            compter_tokens(
                neutraliser(message["content"])
            )
            for message in historique
        ),

        "question": compter_tokens(
            neutraliser_bloc(question)
        ),

        "observations": sum(
            compter_tokens(message["content"])
            for message in messages_observations
        ),

        "entree": entree,

        "reserve_reponse": RESERVE_REPONSE,

        "total": entree + RESERVE_REPONSE
    }


# ==========================================
# 9. TRONCATURE
# ==========================================

def tronquer_texte(texte, limite):

    if limite <= 0:
        return ""

    tokenizer = obtenir_tokenizer()

    tokens = tokenizer.encode(
        texte,
        add_special_tokens=False
    )

    if len(tokens) <= limite:
        return texte

    tokens = tokens[:limite]

    resultat = tokenizer.decode(
        tokens,
        skip_special_tokens=False
    ).rstrip()

    # Vérifier la taille après décodage
    while compter_tokens(resultat) > limite:

        tokens = tokens[:-1]

        resultat = tokenizer.decode(
            tokens,
            skip_special_tokens=False
        ).rstrip()

    return resultat


# ==========================================
# 10. FONCTION PRINCIPALE
# ==========================================

def assembler_fenetre(
    system,
    resume_memoire,
    passages,
    historique,
    question,
    max_tokens=MAX_TOKENS,
    observations=None
):

    # Vérification du budget maximal
    if not RESERVE_REPONSE < max_tokens <= MAX_TOKENS:

        raise ValueError(
            "Taille de fenêtre invalide."
        )

    # Copies pour ne pas modifier les données reçues
    passages = list(passages)
    historique = list(historique)
    observations = list(observations or [])

    # Garder les deux derniers échanges
    # 1 échange = 2 messages
    historique = historique[-(NB_ECHANGES * 2):]

    # Vérifier que les échanges sont complets
    if len(historique) % 2 != 0:

        raise ValueError(
            "Historique incomplet."
        )

    # Vérifier l'alternance user / assistant
    for i, message in enumerate(historique):

        role_attendu = (
            "user" if i % 2 == 0 else "assistant"
        )

        if message["role"] != role_attendu:

            raise ValueError(
                "Historique mal structuré."
            )

    # Classer les passages par pertinence
    passages.sort(
        key=lambda passage: passage["score_rrf"],
        reverse=True
    )

    # Limiter le résumé à 250 tokens
    resume_memoire = tronquer_texte(
        neutraliser(resume_memoire or ""),
        MAX_RESUME
    )

    while True:

        # Calculer le budget
        budget = calculer_budget(
            system,
            resume_memoire,
            passages,
            historique,
            question,
            observations
        )

        # Si le budget est respecté
        if budget["total"] <= max_tokens:

            return construire_messages(
                system,
                resume_memoire,
                passages,
                historique,
                question,
                observations
            )

        # Pendant ReAct, préserver les sources
        # déjà présentées au moteur
        if observations:

            raise ValueError(
                "Budget dépassé pendant la boucle ReAct."
            )

        # Priorité 1 : réduire le résumé
        if resume_memoire:

            taille = compter_tokens(resume_memoire)

            nouveau_resume = tronquer_texte(
                resume_memoire,
                max(0, taille - 50)
            )

            resume_memoire = (
                nouveau_resume
                if nouveau_resume != resume_memoire
                else ""
            )

        # Priorité 2 : retirer le passage
        # le moins pertinent
        elif passages:

            passages.pop()

        # Priorité 3 : retirer le plus ancien échange
        elif historique:

            del historique[:2]

        # Ne jamais supprimer le système
        # ni la nouvelle question
        else:

            raise ValueError(
                "Impossible de respecter "
                "la fenêtre de contexte."
            )
