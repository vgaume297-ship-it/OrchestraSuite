import json

from suite.core import llm, openrouter


def test_new_tools(app_client):
    for tool, api in [("stagecal", "layouts"), ("tonalmatch", "spec")]:
        assert app_client.get(f"/js/tools/{tool}.js").status_code == 200
        assert app_client.get(f"/api/{tool}/{api}").status_code == 200
        assert app_client.get(f"/{tool}/", follow_redirects=False).headers["location"] == f"/#/{tool}"


def test_openrouter(app_client, monkeypatch):
    assert not app_client.get("/api/llm/status").json()["ok"]
    calls = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def read(self):
            return b'{"choices":[{"message":{"content":"{}"},"finish_reason":"stop"}]}'

        def open(self, req, timeout):
            calls.append(req)
            return self

    monkeypatch.setattr(openrouter.urllib.request, "build_opener", lambda *args: Response())
    from fastapi.testclient import TestClient
    client = TestClient(app_client.app, base_url="http://127.0.0.1:8770")
    headers = {"origin": "http://127.0.0.1:8770"}
    body = {"key": "sk-or-test"}
    assert client.put("/api/llm/key", json=body).status_code == 403
    assert client.put("/api/llm/key", json=body, headers=headers).status_code == 200
    assert openrouter.KEY_FILE.stat().st_mode & 0o777 == 0o600
    assert client.post("/api/llm/test").json()["ok"]
    assert llm.chat([{"role": "user", "content": "test"}]) == ("{}", "stop")
    assert calls[-1].full_url == "https://openrouter.ai/api/v1/chat/completions"
    assert calls[-1].get_header("Authorization") == "Bearer sk-or-test"
    payload = json.loads(calls[-1].data)
    assert payload["model"] == "mistralai/mistral-5-nano"
    assert payload["response_format"]["type"] == "json_object"
    assert "sk-or-test" not in client.get("/api/prefs").text
    assert client.put("/api/llm/key", json={"key": ""}, headers=headers).status_code == 200
    assert not openrouter.KEY_FILE.exists()
