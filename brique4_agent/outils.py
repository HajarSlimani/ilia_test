"""Les 5 outils securises d'ILIACode (etudiantes 4.3 et 4.4).

    executer_outil(nom, args, role) -> dict

Cles toujours presentes : "statut" ("ok", "refus" ou "erreur") et "resultat", le texte a donner au
modele (450 tokens au plus). Selon l'outil : "sources", "succes" (lancer_tests), "diff"
(proposer_correction, complet, pour le frontend).

Le role vient TOUJOURS de la session de l'utilisateur, jamais du JSON ecrit par le modele.
Les choix et les mesures sont expliques dans CONCEPTION_OUTILS.md.
"""
import ast
import difflib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

import brique3_rag.rag_service as _rag
import shared.config as _config

# --------------------------------------------------------------- reglages
RACINE = Path(__file__).resolve().parents[1]
TEMPORAIRE = Path(__file__).resolve().parent / "temporaire"
ROLES = ("dev", "testeur", "stagiaire", "admin")
BUDGET = 450                  # tokens par observation (seance 6)
DELAI_TESTS = 10              # secondes (guide de la brique 4)
TAILLE_MAX = 1_000_000        # octets lus par fichier (1Mo)

DEPOT_DIR = Path(getattr(_config, "DEPOT_DIR", RACINE / "brique3_rag" / "depot_entreprise")).resolve()
ACL_PATH = Path(getattr(_config, "ACL_POLICY_PATH", RACINE / "brique3_rag" / "acl_policy.json"))
JOURNAL_PATH = Path(getattr(_config, "LOGS_DIR", RACINE / "brique6_platform" / "backend" / "logs")) / "outils.jsonl"


def _brique3_en_attente():
    """Vrai seulement si acl_policy.json est encore le modele vide. Un fichier abime n'est PAS en attente."""
    try:
        return "_todo" in json.loads(ACL_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return False


if _brique3_en_attente():
    DEPOT_DIR, ACL_PATH = TEMPORAIRE / "depot_entreprise", TEMPORAIRE / "acl_policy.json"

RAG_TEMPORAIRE = not hasattr(_rag, "search_rag")
if RAG_TEMPORAIRE:
    from brique4_agent.temporaire.search_rag_temp import search_rag
else:
    search_rag = _rag.search_rag


def compter_tokens(texte):
    """Estimation prudente (3 caracteres par token). A remplacer par le tokeniseur de Qwen (etudiant 4.1)."""
    return -(-len(texte) // 3)


# --------------------------------------------------------------- les fiches
# Une seule source, outils.json : 4.1 copie les fiches dans la consigne, 4.2 en tire son schema,
# executer_outil les verifie. Fichier absent ou abime : l'import echoue, aucun outil ne tourne.
FICHES_PATH = Path(__file__).resolve().parent / "outils.json"
FICHES_OUTILS = json.loads(FICHES_PATH.read_text(encoding="utf-8"))
TYPES = {"string": str, "integer": int}


class Refus(Exception):
    """L'appel est interdit : l'outil n'est pas lancé."""


class Erreur(Exception):
    """L'appel est permis mais ne peut pas aboutir : le message aide le modele a se corriger."""


# --------------------------------------------------------------- droits et chemins
def _droits():
    """{("docs",): {"dev", ...}}. Fichier absent ou abime : tout est refuse."""
    try:
        droits = json.loads(Path(ACL_PATH).read_text(encoding="utf-8"))
        if not all(isinstance(r, list) for r in droits.values()):
            raise ValueError
        return {tuple(k.strip("/").casefold().split("/")): set(r) for k, r in droits.items()}
    except (OSError, ValueError, AttributeError, TypeError):
        raise Refus("droits d'acces illisibles, tout est refuse") from None


def _permis(relatif, role, droits):
    """La regle du dossier le plus precis l'emporte. Sans regle, c'est non."""
    parts = tuple(p.casefold() for p in relatif.parts)
    for n in range(len(parts), 0, -1):
        if parts[:n] in droits:
            return role in droits[parts[:n]]
    return False


def _fichiers_permis(role):
    """Les fichiers lisibles par ce role, sans suivre un lien qui menerait ailleurs."""
    droits = _droits()
    for f in sorted(DEPOT_DIR.rglob("*")):
        reel = f.resolve()
        if f.is_file() and reel == f and "__pycache__" not in f.parts and _permis(f.relative_to(DEPOT_DIR), role, droits):
            yield f.relative_to(DEPOT_DIR).as_posix()


def _resoudre(chemin):
    """Le chemin relatif reel, ou None s'il sort du depot. resolve() suit .., liens et noms courts."""
    if "\0" in chemin or ":" in chemin or ".." in re.split(r"[\\/]", chemin):
        return None
    try:
        reel = (DEPOT_DIR / chemin).resolve()
        return reel.relative_to(DEPOT_DIR)
    except (OSError, ValueError):
        # ValueError : le chemin est hors du dépôt.
        # OSError : Windows n'a pas pu traiter ce chemin
        return None


def _fichier(chemin, role):
    """Le seul passage vers un fichier : dans le depot, permis au role, existant."""
    relatif = _resoudre(chemin)
    if relatif and _permis(relatif, role, _droits()) and (DEPOT_DIR / relatif).is_file():
        return relatif
    # Meme message pour "interdit" et "inexistant" : le refus ne revele pas l'existence d'un fichier.
    permis = list(_fichiers_permis(role))
    nom = re.split(r"[\\/]", chemin)[-1]
    proches = difflib.get_close_matches(chemin, permis, 3, 0.6) or [p for p in permis if nom and nom in p][:3]
    raise Refus("fichier inexistant ou non autorise" + (f". Fichiers proches : {', '.join(proches)}" if proches else ""))


def _texte(relatif):
    fichier = DEPOT_DIR / relatif
    if fichier.stat().st_size > TAILLE_MAX:
        raise Erreur("fichier trop gros") # si la taille dépasse 1Mo
    try:
        return fichier.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise Erreur("ce fichier n'est pas du texte UTF-8") from None


# --------------------------------------------------------------- mise en forme
def _borner(lignes, budget=BUDGET, suite="[coupe : {n} lignes de plus]"):
    """Garde les premieres lignes qui tiennent. Les outils mettent donc l'important en premier."""
    lignes = [l if len(l) <= 400 else l[:400] + " ..." for l in lignes]
    if compter_tokens("\n".join(lignes)) <= budget:
        return "\n".join(lignes), len(lignes)
    reste, garde = budget - compter_tokens(suite) - 5, 0
    while garde < len(lignes) and compter_tokens("\n".join(lignes[:garde + 1])) <= reste:
        garde += 1
    return "\n".join([*lignes[:garde], suite.format(n=len(lignes) - garde, prochaine=garde)]), garde


def _neutraliser(texte):
    """Un fichier ne peut ni fermer sa balise d'observation ni ouvrir un faux message ChatML."""
    return re.sub(r"<(?=\||/?\s*(observation|passage|question|outils)\b)", "< ", texte, flags=re.I)


def _symboles(arbre):
    """{nom: noeud} des fonctions et classes, methodes comprises (Classe.methode)."""
    trouves = {}

    def visiter(corps, prefixe):
        for n in corps:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                trouves[prefixe + n.name] = n
                if isinstance(n, ast.ClassDef):
                    visiter(n.body, prefixe + n.name + ".")
    visiter(arbre.body, "")
    return trouves


def _arbre(code, quoi):
    try:
        # 'ast.parse' analyse le code et le transforme en arbre
        ## Elle lève "SyntaxError" si le code est cassé
        return ast.parse(code)
    except (SyntaxError, ValueError) as e:
        raise Erreur(f"erreur de syntaxe dans {quoi}, ligne {getattr(e, 'lineno', '?')} : {getattr(e, 'msg', e)}") from None


def _bornes(code, chemin, symbole):
    """Premiere et derniere ligne d'une fonction ou classe, decorateurs compris."""
    connus = _symboles(_arbre(code, chemin))
    if symbole not in connus:
        raise Erreur(f"{symbole} n'existe pas dans {chemin}. Symboles : {', '.join(connus) or 'aucun'}")
    n = connus[symbole]
    return min([n.lineno, *(d.lineno for d in n.decorator_list)]), n.end_lineno


# --------------------------------------------------------------- outil 1
def chercher_dans_depot(role, requete, top_k=3):
    if not 1 <= top_k <= 10 or not requete.strip():
        raise Erreur("requete vide, ou top_k hors de 1 a 10")
    reglage = {"depot": DEPOT_DIR, "acl": ACL_PATH} if RAG_TEMPORAIRE else {}
    passages, droits = search_rag(requete, role, top_k, **reglage)["passages"], _droits()
    # La brique 3 filtre deja. On revérifie : une erreur chez elle ne doit pas devenir une fuite ici.
    passages = [p for p in passages if (r := _resoudre(p["source"])) and _permis(r, role, droits)][:top_k]
    if not passages:
        return {"resultat": "Aucun passage trouve dans le depot."}
    sources = [f"{p['source']}:{p['lignes'][0]}-{p['lignes'][1]}" for p in passages]
    part = BUDGET // len(passages) - 5
    blocs = [_borner([f"[{s}]", *p["texte"].splitlines()], part)[0] for s, p in zip(sources, passages)]
    return {"resultat": "\n\n".join(blocs), "sources": sources}


# --------------------------------------------------------------- outil 2
def lire_fichier(role, chemin, symbole=None, debut=None, fin=None):
    # 1. Est-ce un dosseir?
    relatif = _resoudre(chemin)
    if relatif is not None and (DEPOT_DIR / relatif).is_dir():
        prefixe = "" if relatif == Path(".") else relatif.as_posix() + "/"
        noms = [f for f in _fichiers_permis(role) if f.startswith(prefixe)]
        if noms:
            return {"resultat": _borner(noms)[0]}

    # 2. Contrôler et ouvrin   
    relatif = _fichier(chemin, role)
    # Explication: La variable nom (contient le chemin) servira dans ce que l'outil va rendre 
    #############  par exemple comme source
    code, nom = _texte(relatif), relatif.as_posix()
    lignes = code.splitlines()

    # 3. Quel morceau à montrer?
    if symbole:
        debut, fin = _bornes(code, nom, symbole)
    elif debut is None and fin is None and relatif.suffix == ".py" and compter_tokens(code) > BUDGET:
        # Trop gros pour une observation : le plan du fichier vaut mieux que ses premieres lignes.
        plan = [f"{n.lineno}-{n.end_lineno} {s}" for s, n in _symboles(_arbre(code, nom)).items()]
        if plan:
            return {"resultat": _borner([f"{nom} : {len(lignes)} lignes. Rappelle lire_fichier avec symbole :", *plan])[0], "sources": [nom]}
    
    # 4. Corriger les numéros de lignes
    debut, fin = max(debut or 1, 1), min(fin or len(lignes), len(lignes))
    if debut > fin:
        raise Erreur(f"lignes hors du fichier, qui en compte {len(lignes)}")
    texte, gardees = _borner([f"{i} {l}" for i, l in enumerate(lignes[debut - 1:fin], debut)], BUDGET - 10,
                             "[coupe : {n} lignes de plus, rappelle avec un debut plus grand]")
    return {"resultat": texte, "sources": [f"{nom}:{debut}-{debut + max(gardees, 1) - 1}"]}


# --------------------------------------------------------------- outil 3
def _tuer_arbre(p):
    """kill() ne tue que pytest : il faut aussi tuer ce qu'il a lance."""
    if os.name == "nt":
        try:     # DEVNULL : sans entree standard valide (serveur en arriere-plan), taskkill ne demarre pas
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], stdin=subprocess.DEVNULL, capture_output=True)
        except OSError:
            pass
        p.kill()     # au moins pytest, meme si taskkill a echoue ; sans effet s'il est deja arrete
    else:
        os.killpg(p.pid, 9)
    p.wait()


def _copier_depot(role, copie):
    for nom in _fichiers_permis(role):
        (copie / nom).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(DEPOT_DIR / nom, copie / nom)


def _decrire_echec(cas, probleme):
    """(signature, lignes) : le nom, l'endroit, la ligne en cause et l'erreur, sans le reste de la trace."""
    lignes = (probleme.text or "").splitlines()
    lieux = [m[1].replace("\\", "/") for l in lignes if (m := re.match(r"(\S+\.py:\d+):", l)) and not m[1].startswith("..")]
    cause = [l.rstrip() for l in lignes if re.match(r"[>E]\s", l)]
    if not cause:
        cause = [probleme.get("message", "")]
    if any("ModuleNotFoundError" in l for l in cause):
        cause.append("(module absent du depot, ou dossier non autorise pour ce role)")
    lieu = " -> ".join(dict.fromkeys([lieux[0], lieux[-1]])) if lieux else "endroit inconnu"
    visible = cause[:8]
    return (lieu, re.sub(r"\d+", "#", "\n".join(visible))), [f"{cas.get('name')} ({lieu})", *("  " + re.sub(r"\s{2,}", " ", l) for l in visible)]


def _resumer_rapport(rapport, nom):
    suite = next(rapport.iter("testsuite"))
    total, ignores = int(suite.get("tests")), int(suite.get("skipped"))
    groupes, echecs = {}, 0
    for cas in suite.iter("testcase"):
        probleme = cas.find("failure")
        if probleme is None:
            probleme = cas.find("error")
        if probleme is not None:
            echecs += 1
            signature, lignes = _decrire_echec(cas, probleme)
            groupes.setdefault(signature, [lignes, 0])[1] += 1
    tete = f"{nom} : {total - echecs - ignores} reussis, {echecs} echecs, {ignores} ignores"
    if not total:
        tete = f"{nom} : aucun test trouve"
    blocs = [l for lignes, n in groupes.values() for l in ["", *lignes, *([f"  (et {n - 1} autres echecs identiques)"] if n > 1 else [])]]
    return _borner([tete, *blocs])[0], echecs == 0 and total > 0


def lancer_tests(role, fichier_test):
    # ETAPE 1: Contrôler la demande
    relatif = _fichier(fichier_test, role)
    
    """ 
     2 Conditions s'ajoutent au contrôl:
       a. le fichier doit appartenir au dossier "tests"
       b. le nom du fichier doit être de la forme: test_*.py
       SINON le modèle pourrait faire exécuter n'importe quel fichier .py du dépôt
    """
    if relatif.parts[0].casefold() != "tests" or not re.fullmatch(r"test_\w+\.py", relatif.name):
        raise Refus("seuls les fichiers tests/test_*.py peuvent être lancés")
    
    nom = relatif.as_posix()
    
    
    # ETAPE 2: Créer le dossier jetable
    bac = Path(tempfile.mkdtemp(prefix="iliacode_")).resolve()
    try:
        copie = bac / "depot"
        copie.mkdir()
        # ETAPE 3: Copier les fichiers permis.
        _copier_depot(role, copie)

        # ETAPE 4: Préparer pytest
        shutil.copy(Path(__file__).with_name("garde_tests.py"), bac)
        (bac / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
        paquets = str(Path(importlib.util.find_spec("pytest").origin).parents[1])
        
        # ETAPE 5: Ce que le test voit de la machine
        env = {k: os.environ[k] for k in ("SYSTEMROOT",) if k in os.environ}     # aucune cle ne passe
        env |= {"TEMP": str(bac), "TMP": str(bac), "TMPDIR": str(bac), "PYTHONIOENCODING": "utf-8",
                "PYTHONPATH": os.pathsep.join((str(bac), str(copie), paquets)),
                "ILIACODE_BAC": str(bac), "ILIACODE_PYTEST": paquets,
                "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}     # sinon une extension du PC peut casser les tests
        
        # ETAPE 6: commande
        commande = [sys.executable, "-B", "-m", "pytest", "-p", "garde_tests", "-p", "no:cacheprovider",
                    "-c", str(bac / "pytest.ini"), f"--rootdir={copie}", f"--junitxml={bac / 'rapport.xml'}", nom]
        
        # ETAPE 7: Lancer et attendre
        ## "wb" : écriture (w) en binaire (b). pytest écrira dans "sortie.txt" tout ce qu'il affiche.
        with open(bac / "sortie.txt", "wb") as sortie:     # un fichier : un tuyau resterait bloque par un enfant
           # on utilise "subprocess.Popen" au lieu de "subprocess.run" pour démarrer le 
           # programme et retourner la main sans attendre la fin ce qui permet de mesurer le temps
           # cwd=copie => le dossier de travail
           # env=env => Environnement de travail. Aucune clé secrète de la machine n'est transmise
           # stdin=DEVNULL => Si un test attend une saisie (input()), il reçoit « rien » au lieu de bloquer
           # stdout=sortie => L'affichage normal va dans sortie.txt
           # stderr=STDOUT => Les messages d'erreur vont au même endroit, dans le bon ordre
            p = subprocess.Popen(commande, cwd=copie, env=env, stdin=subprocess.DEVNULL, stdout=sortie,
                                 stderr=subprocess.STDOUT, start_new_session=os.name != "nt")
            try:
                p.wait(DELAI_TESTS)
            except subprocess.TimeoutExpired:
                # Arrête pytest et ce qu'il a lancé
                _tuer_arbre(p)
                return {"resultat": f"{nom} : arrete apres {DELAI_TESTS} secondes, un test boucle ou attend.", "succes": False, "sources": [nom]}
        try:
            # "ET.parse" lit le XML et le transforme en objets Python.
            texte, succes = _resumer_rapport(ET.parse(bac / "rapport.xml"), nom)
            # Vérifier si quelqu'un a modifié le rapport après pytest
            if succes != (p.returncode == 0):          # un test a pu réecrire le rapport
                return {"resultat": f"{nom} : le rapport contredit le code de sortie de pytest, resultat non fiable.", "succes": False, "sources": [nom]}
        
        # ETAPE 11: pas de rapport du tout
        # OSError: rapport.xml n'existe pas
        # ET.ParseError: Le XML est abîmé
        # StopIteration: Aucune <testsuite>
        except (OSError, ET.ParseError, StopIteration):
            # Le code de retour ne suffit pas : os._exit(0) dans un test rend 0 sans rien avoir verifie.
            with open(bac / "sortie.txt", "rb") as f:
                f.seek(0, 2)    # aller à la fin du fichier
                f.seek(max(0, f.tell() - 600)) # donne la taille
                fin = f.read().decode("utf-8", "replace")
            texte, succes = f"{nom} : pytest s'est arrete sans rapport, aucun resultat n'est fiable.\n{fin}", False
        return {"resultat": texte.replace(str(bac), "<bac>"), "succes": succes, "sources": [nom]}
        # statut dit si l'outil a fonctionné.
        # succes dit si le code testé fonctionne.
    finally:
        shutil.rmtree(bac, ignore_errors=True)


# --------------------------------------------------------------- outil 4
def _verifier_avec_ruff(code):
    """[(ligne, message)], ou None si ruff n'est pas installe."""
    if not importlib.util.find_spec("ruff"):
        return None
    r = subprocess.run([sys.executable, "-m", "ruff", "check", "--isolated", "--no-cache", "--select", "E4,E7,E9,F,B",
                        "--output-format", "json", "-"], input=code, capture_output=True, text=True, encoding="utf-8", timeout=DELAI_TESTS)
    try:
        return [(d["location"]["row"], f"{d['code']} {d['message']}") for d in json.loads(r.stdout)]
    except (ValueError, KeyError, TypeError):
        return None


def _verifier_avec_ast(arbre):
    """Quelques bugs courants, quand ruff manque."""
    trouves, importes, vus = [], {}, {}
    utilises = {n.id for n in ast.walk(arbre) if isinstance(n, ast.Name)}
    for n in ast.walk(arbre):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for d in [*n.args.defaults, *n.args.kw_defaults]:
                if isinstance(d, (ast.List, ast.Dict, ast.Set)):
                    trouves.append((d.lineno, f"valeur par defaut mutable ([] ou {{}}) dans {n.name}, partagee entre les appels"))
        elif isinstance(n, ast.ExceptHandler) and n.type is None:
            trouves.append((n.lineno, "except sans type : cache toutes les erreurs"))
        elif isinstance(n, ast.Compare) and any(isinstance(o, (ast.Eq, ast.NotEq)) for o in n.ops) and any(isinstance(c, ast.Constant) and c.value is None for c in n.comparators):
            trouves.append((n.lineno, "comparaison a None : ecrire 'is None'"))
        elif isinstance(n, (ast.Import, ast.ImportFrom)) and getattr(n, "module", "") != "__future__":
            importes |= {(a.asname or a.name).split(".")[0]: n.lineno for a in n.names}
    trouves += [(l, f"import inutilise : {nom}") for nom, l in importes.items() if nom not in utilises and nom != "*"]
    for n in arbre.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if n.name in vus:
                trouves.append((n.lineno, f"{n.name} est deja defini ligne {vus[n.name]}"))
            vus[n.name] = n.lineno
    return sorted(trouves)


def analyser_code(role, chemin):
    relatif = _fichier(chemin, role)
    nom = relatif.as_posix()
    if relatif.suffix != ".py":
        raise Erreur("analyser_code ne lit que les fichiers Python")
    code = _texte(relatif)
    try:
        arbre = ast.parse(code)
    except (SyntaxError, ValueError) as e:
        return {"resultat": f"{nom}:{getattr(e, 'lineno', '?')} erreur de syntaxe : {getattr(e, 'msg', e)}", "sources": [nom]}
    trouves, outil = _verifier_avec_ruff(code), "ruff"
    if trouves is None:
        trouves, outil = _verifier_avec_ast(arbre), "controles internes, ruff absent"
    if not trouves:
        return {"resultat": f"Aucun probleme detecte dans {nom} ({outil}). Les erreurs de logique ne se voient qu'avec les tests.", "sources": [nom]}
    return {"resultat": _borner([f"{len(trouves)} problemes ({outil})", *(f"{nom}:{l} {m}" for l, m in trouves)])[0], "sources": [nom]}


# --------------------------------------------------------------- outil 5
def proposer_correction(role, chemin, nouveau_code, symbole=None):
    relatif = _fichier(chemin, role)
    nom, ancien = relatif.as_posix(), _texte(relatif)
    if symbole:
        debut, fin = _bornes(ancien, nom, symbole)
        lignes = ancien.splitlines(True) # True conserve les retours à la ligne pour pouvoir tout recoller à l'identique.
        
        # 2.3 Mesurer le décalage de la fonction dans l'ancienne version
        marge = re.match(r"\s*", lignes[debut - 1])[0]

        # 2.4 Préparer la nouvelle fonction
        ### Etapes
        ### a. Enlever les retours à la ligne au début et à la fin du code généré
        ### b. Découper le code en lignes puis les stocker dans une liste
        ### c. rstrip() pour enlever les espaces inutiles à droite si elles éxistent
        morceau = [l.rstrip() for l in nouveau_code.strip("\n").splitlines()]
        
        # 2.5 Remettre le décalage
        ### Si la 1ère ligne n'est pas déclé, ajouter devant chaque ligne non vide
        if morceau and not morceau[0].startswith((" ", "\t")):
            morceau = [marge + l if l else l for l in morceau]

        # 2.6 Recoller
        nouveau = "".join(lignes[:debut - 1]) + "\n".join(morceau) + "\n" + "".join(lignes[fin:])
    # Si symbole == None
    else:
        # Ajouter un retour à la ligne s'il n'existe par dans 'nouveau_code'
        nouveau = nouveau_code if nouveau_code.endswith("\n") else nouveau_code + "\n"
    
    # ETAPE 3: Refuser une correction innutile
    if nouveau == ancien:
        raise Erreur("le nouveau code est identique a l'ancien")

    # ETAPE4: Vérifier la correction (concerne uniquement les fichiers .py)
    alertes = []
    if relatif.suffix == ".py":
        apres = _symboles(_arbre(nouveau, "le nouveau code"))          # une correction cassee n'est jamais proposee
        try:
            perdus = [s for s in _symboles(ast.parse(ancien)) if s not in apres]
        except SyntaxError:
            perdus = []
        if perdus:
            # On prévient, et l'utilisateur décide.
            alertes = [f"ATTENTION, cette correction supprime : {', '.join(perdus)}"]

    # ETAPE 5: Calculer la différence
    diff = list(difflib.unified_diff(ancien.splitlines(), nouveau.splitlines(), f"a/{nom}", f"b/{nom}", lineterm=""))
    # ETAPE 6: Rendre le résultat 
    texte = _borner(["Correction proposée, rien n'est écrit, l'utilisateur doit valider.", *alertes, *diff])[0]
    return {"resultat": texte, "diff": "\n".join(diff) + "\n", "sources": [nom]}


# --------------------------------------------------------------- l'executeur
FONCTIONS = {f.__name__: f for f in (chercher_dans_depot, lire_fichier, lancer_tests, analyser_code, proposer_correction)}
PARAMETRES = {f["name"]: f["parameters"] for f in FICHES_OUTILS}
_verrou = threading.Lock()


def _verifier_appel(nom, args, role):
    """ Vérification de la forme de l'outil """

    ## est-ce qu'il s'agit d'un outil déjà défini dans outils.json
    if not isinstance(nom, str) or nom not in FONCTIONS:
        raise Refus(f"outil inconnu. Outils permis : {', '.join(FONCTIONS)}")
    ## est-ce ce rôle est connue?
    if role not in ROLES:
        raise Refus("role inconnu")

    attendu = PARAMETRES[nom]
    ## est-ce que "args" est sous format de dictionnaire
    if not isinstance(args, dict):
        raise Refus("args doit etre un objet JSON")
    ## est-ce que ces erguments sont attendus par l'outil
    for cle, valeur in args.items():
        if cle not in attendu["properties"]:
            raise Refus(f"argument inconnu pour {nom} : {str(cle)[:40]}. Permis : {', '.join(attendu['properties'])}")
        genre = attendu["properties"][cle]["type"]

        ## est-ce que le type de l'argument est correcte?
        if type(valeur) is not TYPES[genre]:          # type() et non isinstance() : True n'est pas un entier ici
            raise Refus(f"{cle} doit etre de type {genre}")
    manquants = [c for c in attendu["required"] if c not in args]
    ## est-ce que tout les arguments requis existent?
    if manquants:
        raise Refus(f"argument manquant pour {nom} : {', '.join(manquants)}")


def _journaliser(nom, args, role, r, duree):
    """Une ligne JSON par appel, meme refuse. Les textes longs sont resumes par leur taille."""
    args = args if isinstance(args, dict) else {"args": args}
    ligne = {"heure": datetime.now().astimezone().isoformat(timespec="seconds"), "outil": str(nom)[:60], "role": str(role)[:20],
             "args": {str(k)[:40]: s if len(s := str(v)) <= 200 else f"<{len(s)} caracteres>" for k, v in args.items()},
             "statut": r["statut"], "motif": r["resultat"][:200] if r["statut"] != "ok" else "", "duree_ms": round(duree * 1000)}
    with _verrou:
        Path(JOURNAL_PATH).parent.mkdir(parents=True, exist_ok=True)
        with open(JOURNAL_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(ligne, ensure_ascii=False) + "\n")


def executer_outil(nom: str, args: dict, role: str) -> dict:
    """Verifie, execute, borne et journalise un appel. Ne leve jamais d'exception vers l'agent."""
    debut = time.perf_counter()
    try:
        _verifier_appel(nom, args, role)
        r = {"statut": "ok", **FONCTIONS[nom](role, **args)}
    except Refus as e:
        r = {"statut": "refus", "resultat": str(e)}
    except Erreur as e:
        r = {"statut": "erreur", "resultat": str(e)}
    except Exception as e:                            # inattendu : le detail ne sort pas, il peut contenir un chemin
        r = {"statut": "erreur", "resultat": f"erreur interne de l'outil ({type(e).__name__})"}
    r["resultat"] = _borner(_neutraliser(r["resultat"]).split("\n"), BUDGET + 20)[0]
    try:
        _journaliser(nom, args, role, r, time.perf_counter() - debut)
    except OSError:
        return {"statut": "erreur", "resultat": "journal indisponible, le resultat n'est pas rendu"}
    return r
