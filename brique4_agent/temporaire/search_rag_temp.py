"""Recherche temporaire, en attendant brique3_rag/rag_service.py (etudiant 3.4).

Meme format de sortie que shared/FORMATS.txt. Le classement compte seulement les mots communs :
il n'y a ni ChromaDB ni BM25 ici, ne pas s'en servir pour juger la qualite du RAG.
"""
import json
import re
from pathlib import Path

ICI = Path(__file__).resolve().parent


def _mots(texte):
    return set(re.findall(r"[a-z0-9]{3,}", texte.lower().replace("_", " ")))


def _passages(fichier, source):
    """Coupe un fichier avant chaque fonction, classe ou section Markdown."""
    lignes = fichier.read_text(encoding="utf-8").splitlines()
    coupes = [i for i, l in enumerate(lignes) if re.match(r"(def |class |## )", l)]
    bornes = sorted({0, *coupes, len(lignes)})
    for debut, fin in zip(bornes, bornes[1:]):
        texte = "\n".join(lignes[debut:fin]).strip()
        if texte:
            yield {"source": source, "lignes": [debut + 1, fin], "texte": texte}


def search_rag(question, role, top_k=3, depot=ICI / "depot_entreprise", acl=ICI / "acl_policy.json"):
    depot, droits = Path(depot), json.loads(Path(acl).read_text(encoding="utf-8"))
    cherches, trouves, filtres = _mots(question), [], 0
    for fichier in sorted(depot.rglob("*")):
        if fichier.suffix not in (".py", ".md") or "__pycache__" in fichier.parts:
            continue
        source = fichier.relative_to(depot).as_posix()
        autorises = droits.get(source.split("/")[0] + "/", [])
        for passage in _passages(fichier, source):
            if role not in autorises:          # filtre ACL AVANT le classement
                filtres += 1
                continue
            score = len(cherches & _mots(passage["texte"] + " " + source))
            if score:
                trouves.append((score, passage))
    trouves.sort(key=lambda t: -t[0])
    passages = [
        {"id": f"P{i}", **p, "score_chroma": 0.0, "score_bm25": float(s), "score_rrf": round(1 / (60 + i), 4)}
        for i, (s, p) in enumerate(trouves[:top_k], 1)
    ]
    return {"passages": passages, "passages_filtres_acl": filtres}
