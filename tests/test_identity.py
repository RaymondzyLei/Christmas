"""邀请、注册、恢复码、换设备登录、退出与 CSRF 防护。"""

from __future__ import annotations

import json

from conftest import INVITE_CODE, invite, post, register


def test_register_requires_invite(client):
    response = post(client, "/api/register", {"name": "小明"})
    assert response.status_code == 403
    assert "邀请码" in response.get_json()["error"]


def test_register_returns_recovery_code(app):
    client = app.test_client()
    invite(client)
    state = post(client, "/api/register", {"name": "小明"}).get_json()
    assert state["me"]["name"] == "小明"
    assert state["me"]["joined"] is False
    recovery = state["me"]["recovery"]
    assert isinstance(recovery, str) and len(recovery.replace("-", "")) >= 16


def test_reopening_invitation_keeps_registered_identity(app):
    client = app.test_client()
    invite(client)
    register(client, "小明")
    post(client, "/api/pair", {"joined": True})
    state = post(client, "/api/invite", {"code": INVITE_CODE}).get_json()
    assert state["me"]["name"] == "小明"
    assert state["me"]["joined"] is True


def test_nickname_must_be_unique(app):
    first = app.test_client()
    invite(first)
    register(first, "小明")

    second = app.test_client()
    invite(second)
    response = post(second, "/api/register", {"name": "小明"})
    assert response.status_code == 409
    assert "昵称" in response.get_json()["error"]


def test_nickname_length_boundaries(app):
    client = app.test_client()
    invite(client)
    assert post(client, "/api/register", {"name": "小"}).status_code == 200

    other = app.test_client()
    invite(other)
    assert post(other, "/api/register", {"name": "一二三四五六七八九十十一"}).status_code == 200

    third = app.test_client()
    invite(third)
    response = post(third, "/api/register", {"name": "一二三四五六七八九十十一二"})
    assert response.status_code == 400
    assert "昵称" in response.get_json()["error"]


def test_blank_nickname_rejected(app):
    client = app.test_client()
    invite(client)
    response = post(client, "/api/register", {"name": "   "})
    assert response.status_code == 400


def test_recovery_code_only_visible_to_owner(app):
    owner = app.test_client()
    invite(owner)
    me = register(owner, "小明")

    other = app.test_client()
    invite(other)
    other_state = post(other, "/api/register", {"name": "小红"}).get_json()

    assert other_state["me"]["recovery"] != me["recovery"]
    assert me["recovery"] not in json.dumps(other_state, ensure_ascii=False)


def test_login_on_another_device(app):
    owner = app.test_client()
    invite(owner)
    me = register(owner, "小明")

    other_device = app.test_client()
    invite(other_device)
    state = post(other_device, "/api/login", {"name": "小明", "recovery": me["recovery"]}).get_json()
    assert state["me"]["name"] == "小明"

    assert other_device.get("/api/state").get_json()["me"]["name"] == "小明"


def test_login_accepts_recovery_without_dashes(app):
    owner = app.test_client()
    invite(owner)
    me = register(owner, "小明")

    other_device = app.test_client()
    invite(other_device)
    response = post(
        other_device,
        "/api/login",
        {"name": "小明", "recovery": me["recovery"].replace("-", "").lower()},
    )
    assert response.status_code == 200


def test_login_with_wrong_recovery(app):
    owner = app.test_client()
    invite(owner)
    register(owner, "小明")

    other_device = app.test_client()
    invite(other_device)
    response = post(other_device, "/api/login", {"name": "小明", "recovery": "AAAAA-BBBBB-CCCCC-DDDDD"})
    assert response.status_code == 401
    assert "恢复码" in response.get_json()["error"]


def test_login_with_unknown_name(app):
    client = app.test_client()
    invite(client)
    response = post(client, "/api/login", {"name": "查无此人", "recovery": "AAAAA-BBBBB-CCCCC-DDDDD"})
    assert response.status_code == 401


def test_logout_clears_session_everywhere(app):
    owner = app.test_client()
    invite(owner)
    me = register(owner, "小明")

    other_device = app.test_client()
    invite(other_device)
    post(other_device, "/api/login", {"name": "小明", "recovery": me["recovery"]})
    assert other_device.get("/api/state").get_json()["me"]["name"] == "小明"

    response = post(owner, "/api/logout")
    assert response.status_code == 200
    assert response.get_json() == {"invited": False}
    assert owner.get("/api/state").get_json() == {"invited": False}
    # 另一台设备也一起退出
    assert other_device.get("/api/state").get_json() == {"invited": False}


def test_post_without_tree_header_is_rejected(client):
    response = client.post("/api/invite", json={"code": INVITE_CODE})
    assert response.status_code == 403
    assert "X-Tree" in response.get_json()["error"]


def test_post_with_wrong_tree_header_is_rejected(client):
    response = client.post("/api/invite", json={"code": INVITE_CODE}, headers={"X-Tree": "0"})
    assert response.status_code == 403


def test_invite_code_never_comes_from_source(app):
    """邀请码只能来自环境变量 / 配置，代码里没有写死。"""
    import app as app_module

    source = open(app_module.__file__, encoding="utf-8").read()
    assert "santa-2026" not in source
