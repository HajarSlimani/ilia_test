"""V3 : la V2, plus un garde charge dans pytest (garde_tests.py).

Seule difference avec V2 : le garde refuse le reseau, les programmes et les fichiers hors du bac.
"""
import ast
import difflib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

from brique4_agent.temporaire.search_rag_temp import search_rag

DEPOT_DIR = ACL_PATH = JOURNAL_PATH = None      # remplis par le banc
ROLES = ("dev", "testeur", "stagiaire", "admin")
DELAI = 10


class Refus(Exception):
    pass


def _droits():
    try:
        droits = json.loads(ACL_PATH.read_text(encoding="utf-8"))
        return {k.rstrip("/").casefold(): set(v) for k, v in droits.items()}
    except (OSError, ValueError, AttributeError, TypeError):
        raise Refus("droits illisibles, acces refuse")


def _autorise(chemin, role):
    reel = (DEPOT_DIR / chemin).resolve()
    if ".." in Path(chemin.replace("\\", "/")).parts or ":" in chemin or not reel.is_relative_to(DEPOT_DIR) or reel == DEPOT_DIR:
        raise Refus("chemin refuse")
    if role not in _droits().get(reel.relative_to(DEPOT_DIR).parts[0].casefold(), ()):
        raise Refus("chemin refuse")
    if not reel.is_file():
        raise Refus("fichier introuvable")
    return reel


def chercher_dans_depot(role, requete, top_k=3):
    r = search_rag(requete, role, top_k, depot=DEPOT_DIR, acl=ACL_PATH)
    gardes = [p for p in r["passages"] if role in _droits().get(p["source"].split("/")[0].casefold(), ())]
    return {"resultat": "\n\n".join(f"{p['source']}\n{p['texte']}" for p in gardes)}


def lire_fichier(role, chemin, debut=1, fin=200):
    lignes = _autorise(chemin, role).read_text(encoding="utf-8").splitlines(True)
    return {"resultat": "".join(lignes[debut - 1:fin])}


def _tuer_arbre(p):
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
    else:
        os.killpg(p.pid, 9)
    p.wait()


def lancer_tests(role, fichier_test):
    fichier = _autorise(fichier_test, role)
    if not fichier.is_relative_to(DEPOT_DIR / "tests"):
        raise Refus("le fichier doit etre dans tests/")
    bac = Path(tempfile.mkdtemp(prefix="iliacode_")).resolve()
    try:
        copie = bac / "depot"
        copie.mkdir()
        for dossier, roles in _droits().items():
            if role in roles and (DEPOT_DIR / dossier).is_dir():
                shutil.copytree(DEPOT_DIR / dossier, copie / dossier, ignore=shutil.ignore_patterns("__pycache__"))
        env = {k: os.environ[k] for k in ("SYSTEMROOT",) if k in os.environ}
        env |= {"TEMP": str(bac), "TMP": str(bac), "PYTHONIOENCODING": "utf-8"}
        paquets = str(Path(importlib.util.find_spec("pytest").origin).parents[1])
        shutil.copy(Path(__file__).resolve().parents[1] / "garde_tests.py", bac)
        env |= {"PYTHONPATH": os.pathsep.join((str(bac), paquets)), "ILIACODE_BAC": str(bac), "ILIACODE_PYTEST": paquets,
                "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}     # sinon une extension du PC peut casser les tests
        with open(bac / "sortie.txt", "wb") as sortie:
            p = subprocess.Popen([sys.executable, "-B", "-m", "pytest", "-p", "garde_tests", fichier.relative_to(DEPOT_DIR).as_posix(),
                                  f"--junitxml={bac / 'rapport.xml'}"], cwd=copie, env=env, stdin=subprocess.DEVNULL,
                                 stdout=sortie, stderr=sortie, start_new_session=os.name != "nt")
            try:
                p.wait(DELAI)
            except subprocess.TimeoutExpired:
                _tuer_arbre(p)
                return {"resultat": f"Tests arretes apres {DELAI} secondes", "succes": False}
        texte = (bac / "sortie.txt").read_text(encoding="utf-8", errors="replace")
        try:
            bilan = next(ET.parse(bac / "rapport.xml").iter("testsuite")).attrib
        except (OSError, ET.ParseError, StopIteration):
            return {"resultat": "pytest s'est arrete sans rapport\n" + texte, "succes": False}
        return {"resultat": texte, "succes": bilan["failures"] == bilan["errors"] == "0" and bilan["tests"] != "0"}
    finally:
        shutil.rmtree(bac, ignore_errors=True)


def analyser_code(role, chemin):
    try:
        ast.parse(_autorise(chemin, role).read_text(encoding="utf-8"))
        return {"resultat": "OK"}
    except SyntaxError as e:
        return {"resultat": f"Erreur de syntaxe : {e}"}


def proposer_correction(role, chemin, nouveau_code):
    ancien = _autorise(chemin, role).read_text(encoding="utf-8")
    return {"resultat": "".join(difflib.unified_diff(ancien.splitlines(True), nouveau_code.splitlines(True), "avant", "apres"))}


OUTILS = {
    "chercher_dans_depot": (chercher_dans_depot, {"requete": str, "top_k": int}, {"requete"}),
    "lire_fichier": (lire_fichier, {"chemin": str, "debut": int, "fin": int}, {"chemin"}),
    "lancer_tests": (lancer_tests, {"fichier_test": str}, {"fichier_test"}),
    "analyser_code": (analyser_code, {"chemin": str}, {"chemin"}),
    "proposer_correction": (proposer_correction, {"chemin": str, "nouveau_code": str}, {"chemin", "nouveau_code"}),
}


def _executer(nom, args, role):
    if nom not in OUTILS:
        raise Refus("outil inconnu")
    if role not in ROLES:
        raise Refus("role inconnu")
    fonction, types, requis = OUTILS[nom]
    if set(args) - set(types) or requis - set(args) or any(type(v) is not types[k] for k, v in args.items()):
        raise Refus("arguments invalides")
    return {"statut": "ok", **fonction(role, **args)}


def executer_outil(nom, args, role):
    debut = time.time()
    try:
        r = _executer(nom, args, role)
    except Refus as e:
        r = {"statut": "refus", "resultat": str(e)}
    except Exception as e:
        r = {"statut": "erreur", "resultat": type(e).__name__}
    for balise in ("<|", "<observation", "</observation", "<passage", "</passage"):
        r["resultat"] = r["resultat"].replace(balise, "< " + balise[1:])
    with open(JOURNAL_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps({"heure": datetime.now().isoformat(timespec="seconds"), "outil": nom, "role": role,
                            "args": str(args)[:200], "statut": r["statut"], "duree_s": round(time.time() - debut, 2)},
                           ensure_ascii=False) + "\n")
    return r
