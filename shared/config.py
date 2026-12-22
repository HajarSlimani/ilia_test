# A implementer
# Lecture du fichier .env (CLE_ILIACODE, URL_COLAB_VLLM) et chemins communs du projet
#
## Exemple de structure a suivre pour que toutes les briques utilisent les memes variables :
##
## import os
## from pathlib import Path
## from dotenv import load_dotenv
##
## load_dotenv()
##
## BASE_DIR = Path(__file__).resolve().parent.parent
## DEPOT_DIR = BASE_DIR / "brique3_rag" / "depot_entreprise"
## ACL_POLICY_PATH = BASE_DIR / "brique3_rag" / "acl_policy.json"
## REGLAGES_PATH = BASE_DIR / "brique1_nlp" / "reglages.json"
## LOGS_DIR = BASE_DIR / "brique6_platform" / "backend" / "logs"
## SESSIONS_DIR = LOGS_DIR / "sessions"
## RESULTS_EVAL_PATH = BASE_DIR / "brique5_sec_eval" / "results" / "metrics_eval.json"
## RESULTS_SEC_PATH = BASE_DIR / "brique5_sec_eval" / "results" / "metrics_security.json"
##
## CLE_ILIACODE = os.getenv("CLE_ILIACODE", "")
## URL_COLAB_VLLM = os.getenv("URL_COLAB_VLLM", "http://127.0.0.1:8001/v1")
##
## # Interrupteur pour travailler en parallele (True = fausses reponses, False = vraies briques)
## USE_MOCKS = False
