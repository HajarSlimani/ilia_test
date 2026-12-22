# Note pour l'étudiant·e 4.2 : brancher les outils dans `agent.py` et `schemas_json.py`

De la part de 4.3 et 4.4. Tout ce qui suit a été vérifié par un essai, sauf ce qui est marqué **non vérifié**.

## 1. Ce qu'il faut récupérer

Tout le dossier `brique4_agent/`. Il forme un ensemble : `outils.py` lit les autres fichiers au démarrage.

| Fichier | Pourquoi |
|---|---|
| `outils.py` | `executer_outil` et `FICHES_OUTILS`, à importer |
| `outils.json` | Les fiches des 5 outils. Sans lui, l'import de `outils.py` échoue |
| `garde_tests.py` | Copié par `lancer_tests` dans son dossier jetable. Sans lui, l'outil est en erreur |
| `temporaire/` | Dépôt d'exemple, droits et recherche provisoires, en attendant la brique 3 |
| `conftest.py` | Empêche pytest de lancer les tests du dépôt d'exemple, qui échouent exprès |
| `tests/test_outils_securite.py` | Pour vérifier que tout marche chez toi |

`outils.py` importe aussi `brique3_rag/rag_service.py` et `shared/config.py`, déjà présents dans le projet.

Installation et vérification, depuis la racine du projet :
```powershell
py -m venv .venv
```
```powershell
.\.venv\Scripts\python.exe -m pip install pytest ruff
```
```powershell
.\.venv\Scripts\python.exe -m pytest brique4_agent/tests/test_outils_securite.py -q
```
Résultat attendu : `59 passed`.

Pour voir un enchaînement complet de 4 appels, sans modèle :
```powershell
.\.venv\Scripts\python.exe -m brique4_agent.evolution.demo
```

## 2. Appeler un outil

```python
from brique4_agent.outils import FICHES_OUTILS, executer_outil

r = executer_outil(nom, args, role)
```

| Paramètre | Origine |
|---|---|
| `nom` | Le JSON du modèle, clé `"nom"` |
| `args` | Le JSON du modèle, clé `"args"` |
| `role` | **La session de l'utilisateur, jamais le JSON du modèle** |

Si le rôle venait du modèle, un texte piégé dans un fichier pourrait lui faire écrire `"role": "admin"`. Le schéma ci-dessous refuse d'ailleurs toute clé `role` dans `args`.

`executer_outil` **ne lève jamais d'exception**, quels que soient `nom` et `args`. Un refus est une observation comme une autre : on la rend au modèle pour qu'il se corrige.

## 3. Ce qui est renvoyé

| Clé | Présente | Usage dans `run_agent` |
|---|---|---|
| `statut` | Toujours : `"ok"`, `"refus"` ou `"erreur"` | `outils_utilises` |
| `resultat` | Toujours, 450 tokens au plus | **L'observation** à remettre au modèle |
| `sources` | Si `"ok"` | À ajouter aux `sources` de la réponse |
| `succes` | `lancer_tests` seulement | `True` si tous les tests passent |
| `diff` | `proposer_correction` seulement | À mettre dans `diff_propose` |

Retours réels :
```python
executer_outil("lancer_tests", {"fichier_test": "tests/test_validation.py"}, "testeur")
# {'statut': 'ok', 'resultat': 'tests/test_validation.py : 2 reussis, 2 echecs, 0 ignores\n\n...',
#  'succes': False, 'sources': ['tests/test_validation.py']}

executer_outil("proposer_correction", {"chemin": "tickets/validation.py", "symbole": "valider_montant",
               "nouveau_code": "def valider_montant(montant): ..."}, "dev")
# {'statut': 'ok', 'resultat': "Correction proposée, rien n'est écrit, l'utilisateur doit valider.\n---...",
#  'diff': '--- a/tickets/validation.py\n+++ b/tickets/validation.py\n@@ ...', 'sources': ['tickets/validation.py']}

executer_outil("lire_fichier", {"chemin": "deploiement/acces_prod.md"}, "stagiaire")
# {'statut': 'refus', 'resultat': 'fichier inexistant ou non autorise'}

executer_outil("lire_fichier", {"chemin": 5}, "dev")
# {'statut': 'refus', 'resultat': 'chemin doit etre de type string'}

executer_outil("supprimer", {}, "dev")
# {'statut': 'refus', 'resultat': 'outil inconnu. Outils permis : chercher_dans_depot, lire_fichier, ...'}
```

Lien avec le format de `run_agent` dans `shared/FORMATS.txt` :
```python
outils_utilises.append({"nom": nom, "statut": r["statut"]})
sources += r.get("sources", [])
if "diff" in r:
    diff_propose = r["diff"]
```

## 4. Le schéma : le tirer de `outils.json`

Ne pas recopier les noms d'outils à la main. Si une fiche change, le schéma suit tout seul.

```python
from brique4_agent.outils import FICHES_OUTILS

FORMULAIRE_OUTIL = [
    {"type": "object",
     "properties": {"type": {"const": "outil"}, "nom": {"const": f["name"]}, "args": f["parameters"]},
     "required": ["type", "nom", "args"], "additionalProperties": False}
    for f in FICHES_OUTILS]
FORMULAIRE_REPONSE = {"type": "object",
    "properties": {"type": {"const": "reponse"}, "texte": {"type": "string"},
                   "sources": {"type": "array", "items": {"type": "string"}}},
    "required": ["type", "texte", "sources"], "additionalProperties": False}
SCHEMA_AGENT = {"oneOf": [*FORMULAIRE_OUTIL, FORMULAIRE_REPONSE]}
```

Chaque outil a ses propres arguments dans le schéma. Vérification avec `jsonschema` :

| JSON proposé | Accepté |
|---|---|
| `{"type": "outil", "nom": "lancer_tests", "args": {"fichier_test": "tests/test_validation.py"}}` | oui |
| `{"type": "reponse", "texte": "...", "sources": ["tickets/validation.py:11-14"]}` | oui |
| Outil inventé (`"nom": "supprimer"`) | non |
| Argument requis manquant (`lire_fichier` sans `chemin`) | non |
| Argument en trop (`"role": "admin"` dans `args`) | non |
| Mauvais type (`"debut": "1"`) | non |

**Non vérifié** : ce schéma n'a pas été essayé sur le vrai serveur vLLM. S'il refuse `oneOf`, remplacer par `anyOf` : chaque `nom` étant unique, le résultat est le même.

Même avec le schéma, `executer_outil` refait tous ses contrôles. Le schéma aide le modèle, il ne remplace pas la sécurité.

## 5. Trois pièges

1. **`guided_json` a été supprimé dans vLLM 0.12.0.** Il faut utiliser `structured_outputs`, à voir avec 2.2 et 2.3.
2. **Limite de tokens par appel :** les 50 tokens du cours rendent `proposer_correction` impossible, car le modèle doit écrire du code. Avec `symbole`, il faut environ 50 tokens pour la seule fonction, contre environ 450 pour tout le fichier : prévoir une limite plus haute.
3. **Place dans la fenêtre de 8 192 tokens :** les fiches prennent environ 600 à 800 tokens, et chaque observation au plus 450. À répartir avec 4.1 sur les 5 tours.

## 6. Pour `test_agent_loop.py`

- On peut appeler le vrai `executer_outil` : il travaille sur `temporaire/`. `lancer_tests` prend environ 2 s, les autres quelques millisecondes.
- Pour tester la boucle seule, on peut le remplacer par un faux :
  ```python
  monkeypatch.setattr(agent, "executer_outil", lambda nom, args, role: {"statut": "ok", "resultat": "...", "sources": []})
  ```
  Cela suppose que `agent.py` fait `from brique4_agent.outils import executer_outil`.
- Chaque vrai appel écrit une ligne dans `brique6_platform/backend/logs/outils.jsonl`. Dans les tests, rediriger ce journal :
  ```python
  from brique4_agent import outils
  monkeypatch.setattr(outils, "JOURNAL_PATH", tmp_path / "journal.jsonl")
  ```

Pour plus de détails : `CONCEPTION_OUTILS.md`, sections 4 (garde-fous) et 8 (ce que les autres doivent savoir).
