# A implementer (Etudiant 4.1)
# Assemblage sous budget strict 8192 tokens dans l'ordre :
# 1. System Prompt fixe (regles + Canari — jamais modifie pour preserver le Cache KV)
# 2. Bloc [RESUME DE LA CONVERSATION] (~200-250 tokens, venant de memory_manager.py)
# 3. Passages RAG autorises (ChromaDB + BM25 + ACL)
# 4. 2 derniers echanges bruts + Nouvelle question + Observations d'outils
