"""测试夹具：临时数据目录 + 可控时钟。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app import create_app
from tree_pair import DRAW_AT

INVITE_CODE = "santa-2026"
SECRET = "test-secret-for-christmas-tree"

TREE_HEADER = {"X-Tree": "1"}


class Clock:
    """可控时钟（毫秒）。"""

    def __init__(self, now: int):
        self.now = now

    def __call__(self) -> int:
        return self.now

    def set(self, now: int) -> None:
        self.now = now

    def advance(self, delta_ms: int) -> None:
        self.now += delta_ms


@pytest.fixture
def clock() -> Clock:
    # 停在报名截止前一小时
    return Clock(DRAW_AT - 3600_000)


@pytest.fixture
def app(tmp_path: Path, clock: Clock):
    application = create_app(
        {
            "TESTING": True,
            "TREE_DATA": str(tmp_path / "data"),
            "TREE_INVITE": INVITE_CODE,
            "TREE_SECRET": SECRET,
            "TREE_CLOCK": clock,
        }
    )
    return application


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def public_dir(tmp_path: Path) -> Path:
    directory = tmp_path / "public"
    (directory / "static").mkdir(parents=True)
    (directory / "index.html").write_text("<!doctype html><title>树</title>", encoding="utf-8")
    (directory / "static" / "app.js").write_text("console.log('tree');", encoding="utf-8")
    return directory


def post(client, path: str, payload=None, **kwargs):
    """带 X-Tree 头的 POST。"""
    headers = dict(TREE_HEADER)
    headers.update(kwargs.pop("headers", {}) or {})
    return client.post(path, json=payload if payload is not None else {}, headers=headers, **kwargs)


def invite(client):
    response = post(client, "/api/invite", {"code": INVITE_CODE})
    assert response.status_code == 200, response.get_json()
    return response.get_json()


def register(client, name: str):
    response = post(client, "/api/register", {"name": name})
    assert response.status_code == 200, response.get_json()
    return response.get_json()["me"]


def joined_client(app, name: str):
    """完成邀请 + 注册的客户端。"""
    client = app.test_client()
    invite(client)
    register(client, name)
    return client


def db_rows(app, sql: str, params=()):
    """直连数据库做白盒断言（抽签结果不会通过接口暴露）。"""
    path = Path(app.config["TREE_DATA"]) / "tree.db"
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()
