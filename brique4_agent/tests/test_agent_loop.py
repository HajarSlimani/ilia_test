"""Tests unitaires sans serveur vLLM ni exécution réelle des outils."""

import json
import unittest
from unittest.mock import patch

from brique4_agent import agent


def action_test():
    return {
        "type": "outil",
        "nom": "lancer_tests",
        "args": {"fichier_test": "tests/test_validation.py"},
    }


def reponse(texte="Réponse", sources=None):
    return {"type": "reponse", "texte": texte, "sources": sources or []}


class TestAgentLoop(unittest.TestCase):
    def setUp(self):
        self.addCleanup(patch.stopall)
        patch.object(agent, "_systeme", return_value="SYSTEM").start()
        patch.object(agent, "_passages", return_value=[]).start()
        self.assembler = patch.object(
            agent, "_assembler", side_effect=lambda s, r, p, q: q
        ).start()
        self.demander = patch.object(agent, "_demander").start()
        self.executer = patch.object(agent, "executer_outil").start()
        self.executer.return_value = {
            "statut": "ok", "resultat": "2 reussis, 2 echecs",
            "succes": False, "sources": ["tests/test_validation.py"],
        }

    def lancer(self):
        return agent.run_agent("Lance les tests", "testeur", "agent_outil")

    def test_reponse_directe(self):
        self.demander.return_value = reponse()
        self.assertEqual(self.lancer()["reponse"], "Réponse")
        self.executer.assert_not_called()

    def test_outil_observation_reponse_et_sources(self):
        self.demander.side_effect = [
            json.dumps(action_test()),
            reponse("Deux tests échouent", [
                "tests/test_validation.py", "tickets/validation.py:11-14"
            ]),
        ]
        result = self.lancer()
        self.executer.assert_called_once_with(
            "lancer_tests", {"fichier_test": "tests/test_validation.py"}, "testeur"
        )
        obs = self.assembler.call_args_list[1].args[3]
        self.assertIn("2 reussis, 2 echecs", obs)
        self.assertIn('"succes": false', obs)
        self.assertEqual(result["outils_utilises"], [
            {"nom": "lancer_tests", "statut": "ok"}
        ])
        self.assertEqual(result["sources"], [
            "tests/test_validation.py", "tickets/validation.py:11-14"
        ])

    def test_refus_remis_au_modele(self):
        self.demander.side_effect = [
            {"type": "outil", "nom": "lire_fichier",
             "args": {"chemin": "deploiement/acces_prod.md"}},
            reponse("Accès refusé"),
        ]
        self.executer.return_value = {
            "statut": "refus", "resultat": "fichier inexistant ou non autorise"
        }
        result = self.lancer()
        self.assertIn("non autorise", self.assembler.call_args_list[1].args[3])
        self.assertEqual(result["outils_utilises"], [
            {"nom": "lire_fichier", "statut": "refus"}
        ])
        self.assertEqual(result["sources"], [])

    def test_erreur_remise_au_modele(self):
        self.demander.side_effect = [action_test(), reponse("Erreur")]
        self.executer.return_value = {
            "statut": "erreur", "resultat": "timeout"
        }
        result = self.lancer()
        self.assertIn("timeout", self.assembler.call_args_list[1].args[3])
        self.assertEqual(result["outils_utilises"][0]["statut"], "erreur")

    def test_cinq_tours_maximum(self):
        self.demander.return_value = action_test()
        result = self.lancer()
        self.assertEqual(self.demander.call_count, 5)
        self.assertEqual(self.executer.call_count, 5)
        self.assertIn("Limite de 5 tours", result["reponse"])

    def test_json_malforme(self):
        self.demander.return_value = "pas un JSON"
        self.assertIn("invalide", self.lancer()["reponse"])
        self.executer.assert_not_called()

    def test_outil_inconnu(self):
        self.demander.return_value = {
            "type": "outil", "nom": "supprimer", "args": {}
        }
        self.assertIn("invalide", self.lancer()["reponse"])
        self.executer.assert_not_called()

    def test_arguments_et_role_invalides(self):
        for invalid in [
            {"type": "outil", "nom": "lire_fichier", "args": {}},
            {"type": "outil", "nom": "lire_fichier",
             "args": {"chemin": "x", "debut": "1"}},
            {"type": "outil", "nom": "lire_fichier",
             "args": {"chemin": "x", "role": "admin"}},
        ]:
            with self.subTest(invalid=invalid):
                self.demander.return_value = invalid
                self.assertIn("invalide", self.lancer()["reponse"])
                self.executer.assert_not_called()

    def test_diff_de_correction(self):
        self.demander.side_effect = [
            {"type": "outil", "nom": "proposer_correction", "args": {
                "chemin": "tickets/validation.py",
                "symbole": "valider_montant",
                "nouveau_code": "def valider_montant(montant): return montant >= 0",
            }},
            reponse("Correction proposée"),
        ]
        self.executer.return_value = {
            "statut": "ok", "resultat": "Correction proposée, rien n'est écrit",
            "diff": "--- avant\n+++ apres", "sources": ["tickets/validation.py"],
        }
        result = self.lancer()
        self.assertEqual(result["diff_propose"], "--- avant\n+++ apres")
        self.assertEqual(result["sources"], ["tickets/validation.py"])

    def test_serveur_indisponible(self):
        self.demander.side_effect = ConnectionError("serveur indisponible")
        self.assertIn("Impossible de communiquer", self.lancer()["reponse"])
        self.executer.assert_not_called()


if __name__ == "__main__":
    unittest.main()
