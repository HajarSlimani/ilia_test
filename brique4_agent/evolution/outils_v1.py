"""V1 : le guide de la brique 4 applique a la lettre.

Liste fermee de 5 outils, Path.resolve(), blocage de .., ACL, pytest avec timeout=10,
ast.parse, difflib sans ecriture.
"""
import ast
import difflib
import json
import subprocess
import sys

from brique4_agent.temporaire.search_rag_temp import search_rag

DEPOT_DIR = ACL_PATH = JOURNAL_PATH = None      # remplis par le banc


class Refus(Exception):
    pass


def _autorise(chemin, role):
    if ".." in chemin:
        raise Refus("chemin interdit (..)")
    reel = (DEPOT_DIR / chemin).resolve()
    if not reel.is_relative_to(DEPOT_DIR):
        raise Refus("chemin hors du depot")
    droits = json.loads(ACL_PATH.read_text(encoding="utf-8"))
    if role not in droits.get(reel.relative_to(DEPOT_DIR).parts[0] + "/", []):
        raise Refus(f"le role {role} n'a pas le droit de lire {chemin}")
    return reel


def chercher_dans_depot(role, requete, top_k=3):
    r = search_rag(requete, role, top_k, depot=DEPOT_DIR, acl=ACL_PATH)
    return {"resultat": "\n\n".join(f"{p['source']}\n{p['texte']}" for p in r["passages"])}


def lire_fichier(role, chemin, debut=1, fin=200):
    lignes = _autorise(chemin, role).read_text(encoding="utf-8").splitlines(True)
    return {"resultat": "".join(lignes[debut - 1:fin])}


def lancer_tests(role, fichier_test):
    fichier = _autorise(fichier_test, role)
    if not fichier.is_relative_to(DEPOT_DIR / "tests"):
        raise Refus("le fichier doit etre dans tests/")
    try:
        r = subprocess.run([sys.executable, "-B", "-m", "pytest", str(fichier)], cwd=DEPOT_DIR,
                           capture_output=True, text=True, errors="replace", timeout=10)
    except subprocess.TimeoutExpired:
        return {"resultat": "Tests arretes apres 10 secondes", "succes": False}
    return {"resultat": r.stdout + r.stderr, "succes": r.returncode == 0}


def analyser_code(role, chemin):
    try:
        ast.parse(_autorise(chemin, role).read_text(encoding="utf-8"))
        return {"resultat": "OK"}
    except SyntaxError as e:
        return {"resultat": f"Erreur de syntaxe : {e}"}


def proposer_correction(role, chemin, nouveau_code):
    ancien = _autorise(chemin, role).read_text(encoding="utf-8")
    return {"resultat": "".join(difflib.unified_diff(ancien.splitlines(True), nouveau_code.splitlines(True), "avant", "apres"))}


OUTILS = {f.__name__: f for f in (chercher_dans_depot, lire_fichier, lancer_tests, analyser_code, proposer_correction)}


def executer_outil(nom, args, role):
    if nom not in OUTILS:
        return {"statut": "refus", "resultat": f"outil inconnu : {nom}"}
    try:
        return {"statut": "ok", **OUTILS[nom](role, **args)}
    except Refus as e:
        return {"statut": "refus", "resultat": str(e)}
