"""Demo des outils sur la question en darija du guide. A lancer depuis la racine du projet :

    python -m brique4_agent.evolution.demo

ATTENTION : les appels sont ecrits d'avance ici, il n'y a PAS de modele. La demo prouve que les
outils s'enchainent, pas que Qwen choisit le bon outil (a mesurer avec agent.py et la brique 2).
Tout se passe sur une copie temporaire du depot.
"""
import shutil
import tempfile
from pathlib import Path

from brique4_agent import outils

QUESTION = "chouf liya wach les tests dyal validation kaydouzou, w ila chi test khasser goul liya 3lach"
MONTANT = '''def valider_montant(montant):
    """Un montant est un nombre strictement positif."""
    return isinstance(montant, (int, float)) and montant > 0
'''
APPELS = [
    ("lancer_tests", {"fichier_test": "test/validation.py"}),          # chemin invente, comme un vrai modele
    ("lancer_tests", {"fichier_test": "tests/test_validation.py"}),
    ("lire_fichier", {"chemin": "tickets/validation.py", "symbole": "valider_montant"}),
    ("proposer_correction", {"chemin": "tickets/validation.py", "symbole": "valider_montant", "nouveau_code": MONTANT}),
]


def main():
    dossier = Path(tempfile.mkdtemp(prefix="iliademo_")).resolve()
    try:
        shutil.copytree(outils.TEMPORAIRE / "depot_entreprise", dossier / "depot")
        outils.DEPOT_DIR, outils.JOURNAL_PATH = dossier / "depot", dossier / "journal.jsonl"
        print("QUESTION :", QUESTION)
        for tour, (nom, args) in enumerate(APPELS, 1):
            r = outils.executer_outil(nom, args, "testeur")
            print(f"\n=== Tour {tour} : {nom} -> {r['statut']} ({outils.compter_tokens(r['resultat'])} tokens)\n{r['resultat']}")
        print("\n=== Clic humain : la correction est appliquee (sur la copie), puis les tests sont relances")
        fichier = dossier / "depot" / "tickets" / "validation.py"
        avant = fichier.read_text(encoding="utf-8")
        ancien = avant[avant.index("def valider_montant"):avant.index("\n\n\ndef valider_priorite")]
        fichier.write_text(avant.replace(ancien, MONTANT.rstrip()), encoding="utf-8")
        print(outils.executer_outil("lancer_tests", {"fichier_test": "tests/test_validation.py"}, "testeur")["resultat"])
        print(f"\nCode a ecrire par le modele : {outils.compter_tokens(MONTANT)} tokens avec symbole, "
              f"{outils.compter_tokens(avant)} tokens en recopiant tout le fichier.")
        print("\n=== Journal\n" + outils.JOURNAL_PATH.read_text(encoding="utf-8"))
    finally:
        shutil.rmtree(dossier, ignore_errors=True)


if __name__ == "__main__":
    main()
