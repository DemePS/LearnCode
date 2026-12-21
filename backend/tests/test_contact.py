"""app/contact.py: the contact form's own endpoint -- no auth, no database, just a Resend HTTP call
that is mocked out here so the suite never makes a real network request."""

from __future__ import annotations

import importlib
import sys
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import contact


@pytest.fixture()
def client(database, data_dir, monkeypatch):
    monkeypatch.setenv("LEARNCODE_AUTH", "off")
    if "app.main" not in sys.modules:
        importlib.import_module("_mock_agent_server")
    main = importlib.import_module("app.main")
    return TestClient(main.app)


def test_missing_api_key_is_a_clean_503(client, monkeypatch):
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    resp = client.post("/api/contact", json={"email": "a@b.com", "message": "hi"})
    assert resp.status_code == 503


def test_empty_email_or_message_is_rejected(client, monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "key")
    assert client.post("/api/contact", json={"email": "", "message": "hi"}).status_code == 422
    assert client.post("/api/contact", json={"email": "a@b.com", "message": ""}).status_code == 422


def test_a_real_looking_message_is_sent_with_the_sender_as_reply_to(client, monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "key")
    sent = {}

    def fake_post(url, *, headers, json, timeout):
        sent["url"] = url
        sent["headers"] = headers
        sent["json"] = json
        return SimpleNamespace(status_code=200, text="{}")

    monkeypatch.setattr(contact.httpx, "post", fake_post)
    resp = client.post(
        "/api/contact",
        json={"name": "Ada", "email": "ada@example.com", "message": "Does this work?"},
    )
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
    assert sent["url"] == contact.RESEND_API_URL
    assert sent["headers"]["Authorization"] == "Bearer key"
    assert sent["json"]["reply_to"] == "ada@example.com"
    assert sent["json"]["to"] == [contact.TO_EMAIL]
    assert "Does this work?" in sent["json"]["text"]
    assert "Ada" in sent["json"]["subject"]


def test_a_rejection_from_resend_is_a_clean_502(client, monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "key")
    monkeypatch.setattr(
        contact.httpx, "post",
        lambda *a, **k: SimpleNamespace(status_code=422, text="bad address"),
    )
    resp = client.post("/api/contact", json={"email": "a@b.com", "message": "hi"})
    assert resp.status_code == 502
