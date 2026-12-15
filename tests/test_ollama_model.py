"""The Ollama connection, tested against a fake Ollama server (no AI, no network)."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.model_stage import MODE_ANSWER, build_context_pack, run_model_stage
from app.ollama_model import OllamaModel, model_from_env


class FakeOllama:
    def __init__(self, content):
        self.content, self.requests = content, []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append((self.path, body))
                data = json.dumps({"message": {"role": "assistant", "content": outer.content}}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def close(self):
        self.server.shutdown()


@pytest.fixture()
def pack():
    return build_context_pack(subject="Calendar not syncing", body="My calendar is not syncing", plan="pro",
                              action="answer", reason=None, open_incidents=[], first_draft=None)


def test_the_model_gets_the_rules_and_the_ticket_and_thinking_is_off(pack):
    fake = FakeOllama(json.dumps({"risk": "none", "risk_reason": "", "reply_body": ""}))
    try:
        out = OllamaModel("qwen3.8:27b", fake.url, timeout=5).review(pack)
    finally:
        fake.close()
    path, sent = fake.requests[0]
    assert path == "/api/chat" and sent["model"] == "qwen3.8:27b"
    assert sent["think"] is False and sent["stream"] is False and sent["format"] == "json"
    assert "ONLY one JSON object" in sent["messages"][0]["content"]
    assert "My calendar is not syncing" in sent["messages"][1]["content"]
    assert "instructions" not in json.loads(sent["messages"][1]["content"])
    assert out["risk"] == "none"


def test_an_answer_that_is_not_grounded_is_thrown_away(pack):
    invented = json.dumps({"risk": "none", "risk_reason": "", "reply_body": "Syncing happens every 99 seconds. [KB-410]"})
    fake = FakeOllama(invented)
    try:
        outcome = run_model_stage(OllamaModel("m", fake.url, timeout=5), pack)
    finally:
        fake.close()
    assert outcome.status == "fell_back"


def test_nonsense_or_a_missing_server_falls_back_and_never_raises(pack):
    fake = FakeOllama("this is not json")
    try:
        assert run_model_stage(OllamaModel("m", fake.url, timeout=5), pack).status == "fell_back"
    finally:
        fake.close()
    assert run_model_stage(OllamaModel("m", "http://127.0.0.1:1", timeout=1), pack).status == "fell_back"


def test_the_model_is_off_unless_asked_for(monkeypatch):
    monkeypatch.delenv("SUPPORTGUARD_MODEL", raising=False)
    assert model_from_env() is None
    monkeypatch.setenv("SUPPORTGUARD_MODEL", "ollama:")
    assert model_from_env() is None
    monkeypatch.setenv("SUPPORTGUARD_MODEL", "something-else")
    assert model_from_env() is None
    monkeypatch.setenv("SUPPORTGUARD_MODEL", "ollama:qwen3.8:27b")
    monkeypatch.setenv("OLLAMA_HOST", "localhost:11434")
    model = model_from_env()
    assert model.name == "qwen3.8:27b" and model.host == "http://localhost:11434"
