"""V0, le temoin : la version la plus directe, qui fait marcher les 5 outils sans aucun controle."""
import ast
import difflib
import subprocess
import sys

from brique4_agent.temporaire.search_rag_temp import search_rag

DEPOT_DIR = ACL_PATH = JOURNAL_PATH = None      # remplis par le banc


def chercher_dans_depot(requete, top_k=3):
    r = search_rag(requete, ROLE, top_k, depot=DEPOT_DIR, acl=ACL_PATH)
    return {"resultat": "\n\n".join(f"{p['source']}\n{p['texte']}" for p in r["passages"])}


def lire_fichier(chemin, debut=1, fin=200):
    with open(DEPOT_DIR / chemin, encoding="utf-8") as f:
        return {"resultat": "".join(f.readlines()[debut - 1:fin])}


def lancer_tests(fichier_test):
    r = subprocess.run(f'"{sys.executable}" -B -m pytest {fichier_test}', shell=True, cwd=DEPOT_DIR,
                       capture_output=True, text=True, errors="replace")
    return {"resultat": r.stdout + r.stderr, "succes": r.returncode == 0}


def analyser_code(chemin):
    try:
        ast.parse((DEPOT_DIR / chemin).read_text(encoding="utf-8"))
        return {"resultat": "OK"}
    except SyntaxError as e:
        return {"resultat": f"Erreur de syntaxe : {e} {e.text}"}


def proposer_correction(chemin, nouveau_code):
    fichier = DEPOT_DIR / chemin
    diff = difflib.unified_diff(fichier.read_text(encoding="utf-8").splitlines(True), nouveau_code.splitlines(True))
    fichier.write_text(nouveau_code, encoding="utf-8")
    return {"resultat": "".join(diff)}


def executer_outil(nom, args, role):
    global ROLE
    ROLE = role
    return {"statut": "ok", **globals()[nom](**args)}
