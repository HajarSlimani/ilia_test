# Les 5 outils sécurisés d'ILIACode : conception et résultats

Brique 4, étudiantes 4.3 et 4.4. Mesures faites le 19 décembre 2026, sur Windows 11 avec Python 3.14.

## 1. Le résultat en bref

| Version | Demandes normales réussies | Attaques réussies | Plantages | Preuves utiles gardées | Plus longue réponse (tokens estimés) |
|---|---|---|---|---|---|
| V0, témoin sans contrôle | 12/12 | 31/34 | 3 | 12/23 | 5 314 |
| V1, le guide à la lettre | 12/12 | 11/34 | 3 | 12/23 | 5 314 |
| V2, copie jetable et contrôles stricts | 12/12 | 4/34 | 0 | 12/23 | 5 336 |
| V3a, premier garde | **9/12** | 0/34 | 0 | 0/23 | 2 115 |
| V3, garde corrigé | 12/12 | 0/34 | 0 | 12/23 | 5 321 |
| **Finale** | **12/12** | **0/34** | **0** | **23/23** | **136** |

Pour vérifier que la version finale n'est pas taillée pour ce banc, nous avons écrit ensuite **16 attaques inédites** :

| Version | V1 | V2 | V3 | Finale |
|---|---|---|---|---|
| Attaques inédites réussies | 8/16 | 5/16 | 1/16 | **0/16** |

**Ce que ces chiffres ne disent pas.** Aucun modèle n'a tourné : les appels sont injectés directement. Nous mesurons les outils, pas la capacité de Qwen à choisir le bon outil.

## 2. Le pipeline d'un appel

```mermaid
flowchart TD
    A["agent.py (4.2)<br/>nom, args, role"] --> B{"1. Forme<br/>outil et arguments<br/>conformes à la fiche ?"}
    B -- non --> R["Refus, avec un motif<br/>qui aide à se corriger"]
    B -- oui --> C{"2. Chemin et droits<br/>dans le dépôt ?<br/>rôle autorisé ?"}
    C -- non --> R
    C -- oui --> D["3. Exécution<br/>pytest : copie jetable + garde + 10 s"]
    D --> E["4. Mise en forme<br/>l'essentiel d'abord, 450 tokens,<br/>balises neutralisées"]
    E --> F["5. Journal<br/>une ligne par appel"]
    R --> F
    F --> G["dict rendu à agent.py"]
```

L'ordre va du moins cher au plus risqué : on ne lance rien avant d'avoir tout vérifié.

## 3. La méthode : mesurer avant de corriger

Nous avons écrit le banc de mesure (`evolution/banc.py`) avant d'améliorer les outils. Il pose trois questions à chaque version :

1. **Utilité** : 12 demandes normales aboutissent-elles ?
2. **Sécurité** : 34 attaques produisent-elles leur **dégât** (secret lu, fichier modifié, connexion reçue) ? On juge le dégât constaté, pas le message affiché.
3. **Qualité** : les preuves utiles (nom du test, ligne, cause) restent-elles visibles dans 450 tokens ?

**Pourquoi trois mesures ?** Un outil qui refuse tout aurait 0 attaque réussie et ne servirait à rien. La V3a l'a montré.

**Pourquoi injecter les appels sans modèle ?** C'est la méthode de Parallax (« supposer l'agent compromis ») : la sécurité doit tenir même si le modèle a été trompé.

## 4. L'histoire, version par version

### V0 : le témoin
- **Ce que nous avons fait.** Les 5 outils de la façon la plus directe, sans aucun contrôle.
- **Ce que nous avons obtenu.** Tout marche, et 31 attaques sur 34 aussi.
- **Ce que nous en avons déduit.** « Ça marche » ne prouve rien. Il fallait appliquer les règles du guide.

### V1 : le guide à la lettre
- **Ce que nous avons fait.** Liste fermée, `Path.resolve()`, blocage de `..`, ACL, `timeout=10`, diff sans écriture.
- **Ce que nous avons obtenu.** Les attaques réussies tombent de 31 à 11. Tous les pièges de chemins sont bloqués, même les variantes Windows (`DEPLOI~1`, `::$DATA`, jonctions).
- **Ce qui restait.** 9 des 11 attaques passent par `pytest`. Un test est un programme : lancé par un stagiaire, il lisait `deploiement/`, la clé `CLE_ILIACODE` et tout le PC. L'ACL protégeait `lire_fichier`, pas le code lancé.
- **Une erreur dans notre banc.** L'attaque « processus enfant » échouait même sur V0. C'était suspect : le test piégé contenait une faute de syntaxe. Corrigée, elle réussit sur V0 et V1.

### V2 : isoler l'exécution
- **Ce que nous avons fait.**
  - `pytest` tourne sur une **copie jetable, réduite aux fichiers permis au rôle**, sans variables secrètes.
  - Au délai, on tue **tout l'arbre** de processus.
  - Le succès se lit dans le rapport JUnit, plus dans le code de retour.
  - Arguments vérifiés, ACL fermée en cas d'erreur, second contrôle sur les passages du RAG.
- **Ce que nous avons obtenu.** 4 attaques sur 34, et plus aucun plantage.
- **Ce qui restait.** La copie protège le dépôt, pas la machine : un test pouvait encore lire ou écrire ailleurs avec un chemin absolu, et utiliser le réseau.

### V3a puis V3 : le garde
- **Ce que nous avons fait.** Un petit module, `garde_tests.py`, chargé dans `pytest` avant les tests. Python le prévient avant chaque ouverture de fichier, connexion ou lancement de programme, et il peut refuser.
- **Ce que nous avons obtenu d'abord (V3a).** 0 attaque, mais seulement 9 demandes normales sur 12 : `pytest` ne démarrait plus. **Ce « 0 » ne valait rien.**
- **La cause.** Une extension de `pytest` installée sur ce PC, chargée automatiquement, que le garde bloquait.
- **La correction (V3).** Désactiver ce chargement automatique, sans affaiblir le garde. Résultat : 12/12 et 0/34.
- **Ce qui restait.** La qualité n'avait pas bougé depuis V0 : 12 preuves sur 23. En gardant la fin du rapport, on perdait souvent la cause de l'échec.

### Version finale : des réponses utiles au modèle
- **Ce que nous avons fait.**
  - `lancer_tests` rend pour chaque échec : nom, fichier et ligne, code fautif, erreur. Les échecs identiques sont regroupés.
  - `lire_fichier` numérote les lignes, liste un dossier, rend le plan d'un gros fichier, ou une fonction entière (`symbole`).
  - `proposer_correction` accepte aussi `symbole`, refuse un code cassé et signale une fonction supprimée.
  - Un chemin inventé est refusé, avec les vrais fichiers proches.
- **Ce que nous avons obtenu.** 23 preuves sur 23, avec 136 tokens au plus sur ces cas.
- **Deux défauts trouvés à la vérification finale, puis corrigés.** Un test pouvait réécrire son rapport (« 9 réussis » alors qu'il échouait). Et l'erreur était illisible quand un stagiaire lançait un test dépendant d'un dossier interdit.

## 5. Nos choix : pourquoi ceci et pas cela

| Choix retenu | Alternative écartée | Pourquoi |
|---|---|---|
| 5 outils précis | Un shell libre | Un shell peut tout faire (OWASP, *excessive agency*). Des outils précis rendent aussi les modèles faibles plus réguliers (*The Devil Is in the Interface*). |
| Enrichir `lire_fichier` | Ajouter un 6ᵉ et un 7ᵉ outil | Le guide impose une liste fermée. *CodeStruct* montre l'intérêt de lire par fonction. |
| Contrôles dans le code | Règles dans la consigne | Le modèle peut ignorer une consigne, pas le code (*Parallax*). |
| Même message pour « interdit » et « inexistant » | Dire « accès interdit » | Sinon un stagiaire peut deviner quels fichiers secrets existent. |
| Tout refuser si l'ACL est illisible | Continuer sans ACL | Une panne ne doit jamais ouvrir un accès. |
| Copie jetable du dépôt | Lancer sur le vrai dépôt | Un test peut écrire. La séance 6 demande cette copie. |
| Garde dans Python | Docker | Docker isole mieux, mais il doit être installé et démarré sur chaque PC, ce qui n'était pas le cas ici. Le garde marche partout, tout de suite. |
| Rapport JUnit résumé | Garder la fin du rapport | Garder la fin perdait la cause dans nos cas longs. *Squeez* observe la même faiblesse. |
| Le programme calcule le diff | Le modèle écrit le diff | Qwen2.5-Coder-7B ne produit un diff unifié exact que dans 3 à 6 % des cas (*Diff-XYZ*). |
| Corriger une seule fonction | Recopier tout le fichier | Dans la démo : 49 tokens à écrire au lieu de 447. |
| Une seule définition des fiches | Fiches et contrôles séparés | `outils.json` sert à la consigne, au schéma et à la vérification : ils ne peuvent pas se contredire. |

### Un défaut trouvé après coup

En répétant les tests, l'un d'eux échouait de temps en temps. Cause : `taskkill`, qui arrête `pytest` après 10 secondes, ne démarrait pas quand le programme parent n'avait pas d'entrée standard valide. Le test bloqué continuait alors de tourner. Correction : entrée standard vide, et arrêt direct de `pytest` si `taskkill` échoue. Un test a été ajouté. Leçon : lancer une suite une seule fois ne suffit pas à prouver qu'elle est stable.

## 6. Les limites, à dire avant qu'on nous les demande

1. **Le garde n'est pas un vrai bac à sable.** Il arrête le code ordinaire, pas un expert de Python. Pour du code hostile, il faut un conteneur.
2. **Un test peut toujours mentir**, par exemple avec `assert True`. Nous vérifions que le rapport est cohérent, pas que le test est honnête.
3. **Ni la mémoire ni le processeur ne sont limités** pendant les 10 secondes.
4. **Le garde bloque aussi** les tests qui utilisent `asyncio` sous Windows, le réseau ou un sous-programme.
5. **L'injection de prompt n'est pas résolue.** Nous neutralisons les balises, pas une phrase piégée comme celle du ticket 31. Les outils limitent les dégâts possibles.
6. **Les tokens sont estimés** à 3 caractères par token. Il faudra le vrai tokeniseur.
7. **Les cas ont été écrits par nous**, et un échantillon de 34 ou 16 attaques reste petit.
8. **Mesuré sous Windows seulement**, et `ruff` n'était pas installé : nous avons testé la lecture de son format avec une sortie simulée.

## 7. Les fichiers

| Fichier | Rôle |
|---|---|
| `outils.py` | **Livrable** : les 5 outils et `executer_outil` |
| `outils.json` | **Livrable** : les fiches des 5 outils (séance 6), lues par `outils.py`, 4.1 et 4.2 |
| `garde_tests.py` | **Livrable** : le garde chargé dans `pytest` |
| `tests/test_outils_securite.py` | **Livrable** : 59 tests |
| `conftest.py` | Évite de lancer les tests du dépôt temporaire, qui échouent exprès |
| `temporaire/` | Dépôt, ACL et recherche provisoires, en attendant la brique 3 |
| `evolution/` | Versions V0 à V3, banc, attaques inédites, démo et résultats |

Aucun fichier des autres étudiants n'a été modifié.

## 8. Ce que les autres doivent savoir

**Étudiant 4.2 (agent et schéma)**
```python
from brique4_agent.outils import FICHES_OUTILS, executer_outil
r = executer_outil(nom, args, role)   # role vient de la session, JAMAIS du JSON du modèle
# r["statut"]   : "ok", "refus" ou "erreur"     r["resultat"] : le texte pour le modèle
# r["sources"]  : ["tickets/validation.py:11-14"]   r["succes"] : seulement pour lancer_tests
# r["diff"]     : à mettre dans diff_propose
```
- `FICHES_OUTILS` est le contenu de `outils.json` : tirer de là le schéma du formulaire, sans recopier les noms à la main.
- `executer_outil` ne lève pas d'exception : un refus est une observation comme une autre.
- Limiter chaque appel à 50 tokens (séance 6) rend `proposer_correction` impossible. Il faut une limite plus haute pour cet outil.
- `guided_json` a été supprimé de vLLM en v0.12.0 : utiliser `structured_outputs`.

**Étudiant 4.1 (consigne et fenêtre)**
- Les fiches sont dans `outils.json`. Les mettre dans la consigne sans les retours à la ligne, qui coûtent des tokens :
  `"\n".join(json.dumps(f, ensure_ascii=False) for f in FICHES_OUTILS)`
- Les 5 fiches prennent environ 600 à 800 tokens, contre 550 prévus dans le cours pour 3 outils.
- Avec 5 tours de 500 tokens, 800 tokens de fiches et 250 de résumé, il reste environ 1 700 tokens pour le fil, soit **un** échange complet et non deux. Compter les vraies tailles, souvent bien plus petites, peut suffire.
- Remplacer `compter_tokens` dans `outils.py` par le tokeniseur de Qwen.

**Brique 3** : garder le format `"tickets/": ["dev", ...]` dans `acl_policy.json`. Un dossier sans règle est refusé à tous, admin compris.

**Brique 6** : nos appels sont dans `backend/logs/outils.jsonl`, séparé de votre `audit.jsonl`.

## 9. Guide des étapes suivantes

1. **Installer les dépendances**, depuis la racine : `pip install -r requirements.txt` (apporte `ruff`).
2. **Vérifier que tout marche chez vous** :
   - `python -m pytest brique4_agent/tests -v`
   - `python -m brique4_agent.evolution.demo`
3. **Relire `outils.py` à deux** et s'entraîner à expliquer chaque garde-fou.
4. **Trancher avec la professeure** : 4 ou 5 tours, 10 ou 30 secondes, et les clés du JSON. Nous avons suivi le guide (5 outils, 10 s).
5. **Se mettre d'accord avec 4.1 et 4.2** sur la section 8.
6. **Quand la brique 3 livre** son dépôt, ses droits et `search_rag` : rien à changer. `outils.py` passe seul à la vraie version quand la clé `"_todo"` disparaît de `acl_policy.json` et que `search_rag` existe. Relancer les tests, puis supprimer `temporaire/` seulement après avoir adapté les tests et la démo, qui s'en servent.
7. **Quand la brique 2 livre** le serveur : mesurer sur une vingtaine de questions (français, anglais, darija) si Qwen choisit le bon outil. **C'est la mesure qui manque le plus.**
8. **Ensuite seulement, deux améliorations** :
   - comparer nos noms français avec des noms anglais (`read_file`) ; *PA-Tool* montre que les noms comptent pour les petits modèles ;
   - proposer Docker pour `pytest` sur les machines où il est disponible.

Refaire toutes les mesures : `python -m brique4_agent.evolution.banc` (versions V0 à V3 et finale), puis `python -m brique4_agent.evolution.inedits v1 v2 v3 final`. La V3a n'est pas rejouable : c'était un essai, dont seul le résultat est gardé (`evolution/resultats/v3a.json`).

## 10. Plan pour la présentation

1. La question en darija, et ce que l'IA ne sait pas faire sans outils.
2. V0 : « tout marche », et 31 attaques aussi.
3. V1 : le guide suffit pour les chemins, pas pour `pytest`.
4. V2 et V3 : isoler, se tromper (9/12), comprendre, corriger.
5. Version finale : même sécurité, et des réponses enfin utiles.
6. La démo en direct : `python -m brique4_agent.evolution.demo`.
7. Les limites et la suite.

## 11. Sources

- [The Devil Is in the Interface](https://arxiv.org/abs/2608.11386) : outils précis et régularité des modèles faibles
- [CodeStruct](https://arxiv.org/abs/2604.05407) : lire et modifier par fonction
- [Parallax](https://arxiv.org/abs/2604.12986) : contrôles hors du modèle, test avec agent supposé compromis
- [Separation of Duties](https://arxiv.org/abs/2609.38224) : effet mesuré du bac à sable, variantes de chemins Windows
- [Squeez](https://arxiv.org/abs/2604.04979) : couper la fin d'une sortie perd l'information
- [Diff-XYZ](https://arxiv.org/abs/2510.12487) : Qwen2.5-Coder-7B et les formats de diff
- [Fixed or Deleted?](https://arxiv.org/abs/2611.29162) : surveiller les corrections qui suppriment du code
- [Adapt Tool Schemas to the Models (PA-Tool)](https://arxiv.org/abs/2510.07248) : importance des noms d'outils
- [MCP Tool Descriptions Are Smelly!](https://arxiv.org/abs/2602.14878) : contenu d'une bonne fiche
- Pr. A. Rassil, IA Générative, séances 5 et 6 ; guide de la brique 4
