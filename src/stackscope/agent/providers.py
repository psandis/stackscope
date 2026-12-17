"""Chat Completions adapters for optional map layout proposals."""

import json
import os
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import Request, urlopen


PROVIDERS = {
    "openai": ("https://api.openai.com/v1", "OPENAI_API_KEY"),
    "claude": ("https://api.anthropic.com/v1", "ANTHROPIC_API_KEY"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY"),
    "grok": ("https://api.x.ai/v1", "XAI_API_KEY"),
    "ollama": ("http://127.0.0.1:11434/v1", None),
}

INSTRUCTIONS = (
    "Reorder the numbers inside each lane to minimize edge crossings, then edge length. "
    "Keep every number exactly once in its original lane. Keep lanes in their original order. "
    'Return only a JSON object of the form {"lanes":[[0,1],[3,2]]}, without Markdown.'
)


def select_model(spec: str, model: str | None) -> tuple[str, str | None]:
    provider, separator, inline = spec.partition(":")
    if separator and (model or not inline.strip()):
        raise ValueError("specify one model using provider:model or --model")
    if provider == "local":
        if separator or model:
            raise ValueError("--agent local uses no model")
        return provider, None
    if provider not in PROVIDERS:
        raise ValueError("choose local or one of: " + ", ".join(PROVIDERS))
    selected = inline or model or os.getenv(f"{provider.upper()}_MODEL")
    if not selected or not selected.strip():
        raise ValueError(f"specify --agent {provider}:MODEL, --model or {provider.upper()}_MODEL")
    variable = PROVIDERS[provider][1]
    if variable and not os.getenv(variable):
        raise ValueError(f"set {variable} for --agent {provider}")
    return provider, selected.strip()


def propose(provider: str, payload: dict, model: str) -> list:
    return request_json(provider, payload, model, INSTRUCTIONS, "lanes")


def request_json(provider: str, payload: dict, model: str, instructions: str, field: str) -> list:
    base, variable = PROVIDERS[provider]
    headers = {"Content-Type": "application/json"}
    if variable:
        key = os.getenv(variable)
        if not key:
            raise ValueError(f"set {variable} for --agent {provider}")
        headers["Authorization"] = f"Bearer {key}"
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": instructions},
            {"role": "user", "content": json.dumps(payload)},
        ],
    }
    if provider == "openai":
        body["store"] = False
        body["response_format"] = {"type": "json_object"}
    request = Request(f"{base}/chat/completions", data=json.dumps(body).encode(), headers=headers)
    try:
        with urlopen(request, timeout=30) as response:
            result = json.load(response)
        choice = result["choices"][0]
        if choice.get("finish_reason") != "stop":
            raise ValueError("incomplete response")
        proposal = json.loads(choice["message"]["content"])
        if not isinstance(proposal, dict) or set(proposal) != {field} or not isinstance(proposal[field], list):
            raise ValueError("unexpected operations")
        return proposal[field]
    except HTTPError as error:
        raise ValueError(f"{provider} request failed (HTTP {error.code})") from error
    except (HTTPException, OSError) as error:
        raise ValueError(f"could not connect to {provider}") from error
    except (AttributeError, IndexError, KeyError, TypeError, ValueError) as error:
        raise ValueError(f"{provider} returned an incomplete or invalid {field} response") from error
