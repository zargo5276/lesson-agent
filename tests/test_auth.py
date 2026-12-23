import sqlite3
from urllib.parse import parse_qs, urlparse

import pytest
from conftest import lesson, sign_in
from test_main import chat

from app import auth
from app.store import Store

REAL_GOOGLE = auth.google


def test_guest_sees_login_page_and_cannot_use_api(guest):
    assert "Google로 로그인" in guest.get("/").text
    assert guest.get("/api/me").status_code == 401
    assert guest.get("/api/session/x").status_code == 401
    assert guest.post("/api/chat", json={"message": "a"}).status_code == 401
    assert guest.post("/api/approve", json={"session_id": "x", "revision": 1}).status_code == 401


def test_login_then_logout(client):
    assert "요청이나 고칠 점" in client.get("/").text
    assert client.get("/api/me").json() == {"name": "김강사", "email": "1@example.com", "session": None}
    assert client.post("/logout").status_code == 204
    assert client.get("/api/me").status_code == 401
    assert "Google로 로그인" in client.get("/").text


def test_forged_cookie_is_refused(guest):
    guest.cookies.set("lesson_login", "eyJ1c2VyIjogeyJpZCI6ICIxIn19.abc.def")
    assert guest.get("/api/me").status_code == 401


def test_other_account_cannot_see_or_change_my_lesson(client, script):
    script(("Lesson", lesson()))
    mine = chat(client)[-1]
    sid = mine["session_id"]
    assert client.get("/api/me").json()["session"]["session_id"] == sid
    sign_in(client, "2", "박강사")
    assert client.get("/api/me").json()["session"] is None
    assert client.get(f"/api/session/{sid}").status_code == 404
    assert client.post("/api/chat", json={"message": "a", "session_id": sid}).status_code == 404
    assert client.post("/api/approve", json={"session_id": sid, "revision": mine["revision"]}).status_code == 404
    sign_in(client, "1")
    assert client.get("/api/me").json()["session"]["session_id"] == sid


def test_old_file_without_owner_goes_to_first_login(tmp_path):
    db = sqlite3.connect(tmp_path / "old.db")
    db.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, messages BLOB, log TEXT NOT NULL DEFAULT '[]', "
               "found TEXT NOT NULL DEFAULT '[]', lesson TEXT, revision INTEGER NOT NULL DEFAULT 0, saved TEXT)")
    db.execute("INSERT INTO sessions (id) VALUES ('old')")
    db.commit()
    db.close()
    store = Store(tmp_path / "old.db")
    store.claim("1")
    store.claim("2")
    assert store.latest("1") == "old" and store.latest("2") is None


@pytest.mark.parametrize("query, result", [("error=access_denied", "cancelled"), ("code=a&state=forged", "failed")])
def test_cancelled_or_forged_callback_does_not_log_in(guest, monkeypatch, query, result):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "secret")
    monkeypatch.setattr(auth, "google", REAL_GOOGLE)
    r = guest.get(f"/auth/callback?{query}", follow_redirects=False)
    assert r.headers["location"] == f"/?login={result}"
    assert guest.get("/api/me").status_code == 401


def test_login_sends_state_nonce_and_pkce(guest, monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "secret")

    def offline():
        client = REAL_GOOGLE()
        client.server_metadata = {"authorization_endpoint": "https://accounts.example/auth", "_loaded_at": 9e9}
        return client

    monkeypatch.setattr(auth, "google", offline)
    url = guest.get("/login", follow_redirects=False).headers["location"]
    sent = parse_qs(urlparse(url).query)
    assert sent["redirect_uri"] == ["http://testserver/auth/callback"]
    assert sent["scope"] == ["openid email profile"] and sent["code_challenge_method"] == ["S256"]
    assert sent["state"] and sent["nonce"] and "secret" not in url


def test_missing_setup_is_explained(guest, monkeypatch):
    monkeypatch.setattr(auth, "google", lambda: None)
    assert guest.get("/login", follow_redirects=False).headers["location"] == "/?login=setup"
