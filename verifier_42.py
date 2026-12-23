"""Lance les tests isolés dans ce processus uniquement, depuis la racine."""
import sys
from types import ModuleType

if __name__ == "__main__":
    import pytest
    # Substituts d'import uniquement. Aucun serveur ni dépôt réel.
    for parent, enfant in [("shared", "config"), ("brique3_rag", "rag_service")]:
        module = sys.modules[parent] = ModuleType(parent)
        nom = parent + "." + enfant
        sous_module = sys.modules[nom] = ModuleType(nom)
        setattr(module, enfant, sous_module)
    def recherche_absente(*args, **kwargs):
        raise AssertionError("Recherche externe inattendue")
    sys.modules["brique3_rag.rag_service"].search_rag = recherche_absente
    sys.modules["transformers"] = ModuleType("transformers")
    sys.modules["transformers"].AutoTokenizer = None
    sys.exit(pytest.main(["-q", "brique4_agent/tests/test_agent_loop.py"]))
