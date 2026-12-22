import requests

URL = "http://localhost:8000/v1/chat/completions"
MODELE = "Qwen/Qwen2.5-1.5B-Instruct"

def demander(prompt, type_demande, schema_json):
    messages = prompt if isinstance(prompt, list) else [{"role": "user", "content": prompt}]
    r = requests.post(URL, json={
        "model": MODELE,
        "messages": messages,
        "temperature": 0,
        "max_tokens": 800,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "agent", "schema": schema_json},
        },
    }, timeout=120)
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]