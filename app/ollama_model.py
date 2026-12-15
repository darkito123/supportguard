"""A real language model for the model stage, run locally with Ollama (free, nothing leaves the computer).

Turn it on with an environment variable, then start SupportGuard as usual:

    SUPPORTGUARD_MODEL=ollama:qwen3.8:27b          (the model you pulled with `ollama pull`)
    OLLAMA_HOST=http://localhost:11434             (optional, this is the default)

With nothing set, SupportGuard works exactly as before, with no model.

This file only TALKS to the model. What the model may do, and how its answer is checked, is decided in
app/model_stage.py: a model can only write a reply from the allowed manual sections, a reply that
is not grounded in them is thrown away, and it can never change a route. If Ollama is off, slow or
returns nonsense, the pipeline keeps the first draft (see run_model_stage).
"""
import json
import os
import urllib.error
import urllib.request
from typing import Any, Dict, Optional

DEFAULT_HOST = "http://localhost:11434"
DEFAULT_TIMEOUT = 600.0        # a 27B model that spills out of video memory can take minutes for a first answer
PREFIX = "ollama:"


class OllamaModel:
    """Anything with review(pack) -> dict is a model for run_model_stage."""

    def __init__(self, name: str, host: str = DEFAULT_HOST, timeout: float = DEFAULT_TIMEOUT):
        self.name = name
        self.host = host.rstrip("/")
        self.timeout = timeout

    def messages(self, pack: Dict[str, Any]) -> list:
        rules = (pack["instructions"] + "\n\nReturn ONLY one JSON object with exactly these keys: "
                 + json.dumps(pack["output_format"]))
        data = {k: v for k, v in pack.items() if k not in ("instructions", "output_format")}
        return [{"role": "system", "content": rules},
                {"role": "user", "content": json.dumps(data, ensure_ascii=False)}]

    def review(self, pack: Dict[str, Any]) -> Dict[str, Any]:
        payload = {
            "model": self.name,
            "messages": self.messages(pack),
            "stream": False,
            "format": "json",
            "think": False,                        # no long reasoning: the grounding check does the checking
            "options": {"temperature": 0.2, "num_ctx": 8192},
        }
        request = urllib.request.Request(self.host + "/api/chat", data=json.dumps(payload).encode("utf-8"),
                                         headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(request, timeout=self.timeout) as response:   # noqa: S310 (own machine)
            answer = json.loads(response.read())
        return json.loads(answer["message"]["content"])    # not JSON -> an error -> run_model_stage falls back


_MODEL: Optional[OllamaModel] = None
_MODEL_KEY: Optional[str] = None


def model_from_env() -> Optional[OllamaModel]:
    """The model asked for in SUPPORTGUARD_MODEL, or None (no model)."""
    global _MODEL, _MODEL_KEY
    value = os.environ.get("SUPPORTGUARD_MODEL", "").strip()
    if not value.startswith(PREFIX) or len(value) == len(PREFIX):
        return None
    host = os.environ.get("OLLAMA_HOST", DEFAULT_HOST).strip() or DEFAULT_HOST
    if not host.startswith("http"):
        host = "http://" + host
    key = value + "|" + host
    if _MODEL is None or _MODEL_KEY != key:
        _MODEL, _MODEL_KEY = OllamaModel(value[len(PREFIX):], host), key
    return _MODEL
