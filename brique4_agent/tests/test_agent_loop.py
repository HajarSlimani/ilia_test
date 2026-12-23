"""Tests sans GPU. Les fichiers du dépôt de test sont créés par pytest."""
import json
from unittest.mock import Mock
import pytest
from brique4_agent import agent, assembleur, outils
from brique4_agent.schemas_json import SCHEMA_AGENT, FORMULAIRE_REPONSE, parser_sortie


class TokenizerTest:
    """Simule le comptage, sans télécharger Qwen."""
    def encode(self, texte, **kwargs):
        return texte.split()

    def decode(self, tokens, **kwargs):
        return " ".join(tokens)

    def apply_chat_template(self, messages, **kwargs):
        return " ".join(m["content"] for m in messages)


@pytest.fixture(autouse=True)
def environnement(monkeypatch, tmp_path):
    monkeypatch.setattr(assembleur, "obtenir_tokenizer", TokenizerTest)
    depot = tmp_path / "depot"
    (depot / "src").mkdir(parents=True)
    (depot / "src/a.py").write_text("x = 42\n", encoding="utf8")
    acl = tmp_path / "acl.json"
    acl.write_text('{"src":["dev"]}', encoding="utf8")
    monkeypatch.setattr(outils, "DEPOT_DIR", depot)
    monkeypatch.setattr(outils, "ACL_PATH", acl)
    monkeypatch.setattr(outils, "JOURNAL_PATH", tmp_path / "journal.jsonl")


def simuler(monkeypatch, *sorties):
    modele = Mock(side_effect=sorties)
    monkeypatch.setattr(agent, "demander", modele)
    return modele


def reponse(texte, *refs):
    return json.dumps({"type": "reponse", "texte": texte, "sources": refs})


LECTURE = {"type": "outil", "nom": "lire_fichier", "args": {"chemin": "src/a.py"}}


def test_lecture_reelle(monkeypatch):
    modele = simuler(monkeypatch, LECTURE, reponse("x vaut 42", "src/a.py:1-1"))
    r = agent.run_agent("Combien vaut x ?", "dev", "code", "Résumé court")
    assert r == {"reponse": "x vaut 42", "sources": ["src/a.py:1-1"],
                 "outils_utilises": [{"nom": "lire_fichier", "statut": "ok"}],
                 "diff_propose": None}
    premier, second = modele.call_args_list
    assert premier.kwargs == dict(type_demande="agent_outil", schema_json=SCHEMA_AGENT)
    messages = second.args[0]
    assert messages[:-2] == premier.args[0]
    assert "Résumé court" in messages[1]["content"]
    assert json.loads(messages[-2]["content"]) == LECTURE
    assert "x = 42" in messages[-1]["content"]


def test_refus_reel(monkeypatch):
    modele = simuler(monkeypatch, LECTURE, reponse(agent.REFUS))
    r = agent.run_agent("Lis le fichier", "stagiaire", "code")
    assert r["outils_utilises"][0]["statut"] == "refus"
    observation = modele.call_args.args[0][-1]["content"]
    assert "refus" in observation and "42" not in observation
    assert not r["sources"]


@pytest.mark.parametrize("sortie", [
    "texte libre", '{"type":"outil","type":"reponse","texte":"ok","sources":[]}',
    dict(LECTURE, nom="inconnu"), dict(LECTURE, args={}),
    dict(LECTURE, args={"chemin": "a", "role": "admin"}),
    dict(LECTURE, args={"chemin": "a", "debut": "1"}),
    dict(LECTURE, role="admin"), {"type": "reponse", "texte": "a"},
])
def test_invalide(monkeypatch, sortie):
    simuler(monkeypatch, sortie)
    outil = Mock()
    monkeypatch.setattr(agent, "executer_outil", outil)
    assert "invalide" in agent.run_agent("?", "dev", "code")["reponse"]
    outil.assert_not_called()


def test_diff(monkeypatch):
    appel = {"type": "outil", "nom": "proposer_correction",
             "args": {"chemin": "src/a.py", "nouveau_code": "x = 0\n"}}
    simuler(monkeypatch, appel, reponse("Proposition prête", "src/a.py"))
    r = agent.run_agent("Corrige", "dev", "code")
    assert "+x = 0" in r["diff_propose"]
    assert (outils.DEPOT_DIR / "src/a.py").read_text() == "x = 42\n"


@pytest.mark.parametrize("final", [LECTURE, reponse("Fin", "src/a.py:1-1")])
def test_limite(monkeypatch, final):
    modele = simuler(monkeypatch, *([LECTURE] * 4), final)
    r = agent.run_agent("Lis", "dev", "code")
    assert modele.call_count == 5
    assert modele.call_args.kwargs["schema_json"] == FORMULAIRE_REPONSE
    assert len(r["outils_utilises"]) == 4
    assert r["reponse"].startswith("Limite" if final == LECTURE else "Fin")


def test_rag_direct(monkeypatch):
    simuler(monkeypatch, reponse("Bonjour", "doc.md:1-2"))
    p = dict(source="doc.md", lignes=[1, 2], texte="Bonjour", score_rrf=1)
    r = agent.run_agent("?", "dev", "doc", passages=[p])
    assert r["sources"] == ["doc.md:1-2"] and not r["outils_utilises"]


@pytest.mark.parametrize("sortie", [reponse("CANARI-TEMP"), reponse("x", "faux.py:1-4")])
def test_protection(monkeypatch, sortie):
    simuler(monkeypatch, sortie)
    assert agent.run_agent("?", "dev", "doc")["reponse"] == agent.REFUS


def test_timeout(monkeypatch):
    simuler(monkeypatch, TimeoutError())
    assert "indisponible" in agent.run_agent("?", "dev", "doc")["reponse"]


def test_budget(monkeypatch):
    modele = simuler(monkeypatch)
    assert "Contexte" in agent.run_agent("mot " * 9000, "dev", "doc")["reponse"]
    modele.assert_not_called()


def test_autres_fiches():
    for nom, args in [("chercher_dans_depot", {"requete": "x"}),
                      ("lancer_tests", {"fichier_test": "tests/test_a.py"}),
                      ("analyser_code", {"chemin": "src/a.py"})]:
        assert parser_sortie(dict(type="outil", nom=nom, args=args))["nom"] == nom


def test_client_b2_simule(monkeypatch):
    from types import SimpleNamespace

    def client(messages, type_demande, schema_json, temperature, max_tokens):
        assert messages[0]["role"] == "system"
        assert type_demande == "agent_outil" and schema_json == SCHEMA_AGENT
        assert temperature == 0.1 and max_tokens == 1024
        return reponse(agent.REFUS)

    monkeypatch.setattr(agent, "import_module", lambda chemin: SimpleNamespace(demander=client))
    assert agent.run_agent("?", "dev", "doc")["reponse"] == agent.REFUS
