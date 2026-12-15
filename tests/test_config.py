"""环境变量与配置契约：邀请码、密钥、Cookie 路径与 Secure 标记。"""

from __future__ import annotations

import pytest

from app import create_app


def _env(monkeypatch, tmp_path, **values):
    monkeypatch.setenv("TREE_DATA", str(tmp_path / "data"))
    for key, value in values.items():
        if value is None:
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, value)


def test_missing_invite_code_refuses_to_start(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path, TREE_INVITE=None)
    with pytest.raises(RuntimeError) as error:
        create_app()
    assert "TREE_INVITE" in str(error.value)


def test_blank_invite_code_refuses_to_start(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path, TREE_INVITE="   ")
    with pytest.raises(RuntimeError):
        create_app()


def test_invite_code_comes_from_environment(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path, TREE_INVITE="from-env", TREE_SECRET="env-secret")
    app = create_app()
    client = app.test_client()
    response = client.post("/api/invite", json={"code": "from-env"}, headers={"X-Tree": "1"})
    assert response.status_code == 200
    assert response.get_json()["invite"] == "from-env"

    wrong = client.post("/api/invite", json={"code": "other"}, headers={"X-Tree": "1"})
    assert wrong.status_code == 403


def test_cookie_path_follows_prefix(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path, TREE_INVITE="code", TREE_SECRET="s", TREE_PREFIX="/christmas")
    app = create_app()
    client = app.test_client()
    response = client.post("/api/invite", json={"code": "code"}, headers={"X-Tree": "1"})
    assert "Path=/christmas" in response.headers["Set-Cookie"]


def test_prefix_with_trailing_slash_is_normalized(monkeypatch, tmp_path):
    """systemd 里写的是 TREE_PREFIX=/christmas/，尾部斜杠要去掉。"""
    _env(monkeypatch, tmp_path, TREE_INVITE="code", TREE_SECRET="s", TREE_PREFIX="/christmas/")
    app = create_app()
    client = app.test_client()
    response = client.post("/api/invite", json={"code": "code"}, headers={"X-Tree": "1"})
    assert "Path=/christmas;" in response.headers["Set-Cookie"]


def test_secure_cookie_flag(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path, TREE_INVITE="code", TREE_SECRET="s", TREE_SECURE="1")
    app = create_app()
    client = app.test_client()
    response = client.post("/api/invite", json={"code": "code"}, headers={"X-Tree": "1"})
    cookie = response.headers["Set-Cookie"]
    assert "Secure" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=Lax" in cookie


def test_cookie_is_not_secure_by_default(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path, TREE_INVITE="code", TREE_SECRET="s")
    app = create_app()
    client = app.test_client()
    response = client.post("/api/invite", json={"code": "code"}, headers={"X-Tree": "1"})
    assert "Secure" not in response.headers["Set-Cookie"]


def test_secret_is_persisted_when_env_is_missing(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path, TREE_INVITE="code", TREE_SECRET=None)
    app = create_app()
    secret_file = tmp_path / "data" / ".tree_secret"
    assert secret_file.exists()

    again = create_app()
    assert again.config["SECRET_KEY"] == app.config["SECRET_KEY"]


def test_session_survives_restart(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path, TREE_INVITE="code", TREE_SECRET="persistent-secret")
    app = create_app()
    client = app.test_client()
    response = client.post("/api/invite", json={"code": "code"}, headers={"X-Tree": "1"})
    cookie = response.headers["Set-Cookie"].split(";")[0]

    restarted = create_app()
    new_client = restarted.test_client()
    new_client.set_cookie("tree_session", cookie.split("=", 1)[1])
    assert new_client.get("/api/state").get_json()["invited"] is True


def test_data_dir_contains_database_and_photos(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path, TREE_INVITE="code", TREE_SECRET="s")
    app = create_app()
    assert (tmp_path / "data" / "tree.db").exists()
    assert (tmp_path / "data" / "photos").is_dir()
    assert app.config["TREE_DATA"] == str((tmp_path / "data").resolve())
