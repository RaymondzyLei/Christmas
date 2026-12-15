"""入口页面、静态资源与 /api/state 的契约。"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import tree_pair
from conftest import INVITE_CODE, post

STATE_KEYS = {
    "invited",
    "invite",
    "me",
    "wishes",
    "photos",
    "people",
    "finale",
    "threshold",
    "pair",
    "now",
    "drawAt",
    "revealAt",
    "finaleAt",
}


def test_state_without_invite_is_minimal(client):
    response = client.get("/api/state")
    assert response.status_code == 200
    assert response.get_json() == {"invited": False}


def test_state_rejects_unknown_invite_code(client):
    response = post(client, "/api/invite", {"code": "not-the-code"})
    assert response.status_code == 403
    assert "邀请码" in response.get_json()["error"]
    assert client.get("/api/state").get_json() == {"invited": False}


def test_state_after_invite_has_full_shape(client):
    state = post(client, "/api/invite", {"code": INVITE_CODE}).get_json()
    assert state["invited"] is True
    assert state["invite"] == INVITE_CODE
    assert set(state) == STATE_KEYS
    assert state["me"] is None
    assert state["wishes"] == []
    assert state["photos"] == []
    assert state["people"] == []
    assert state["finale"] is False
    assert state["threshold"] == 20
    assert state["pair"] == {"phase": "signup", "count": 0, "alias": None, "target": None}


def test_invite_requires_code(client):
    response = post(client, "/api/invite", {"code": ""})
    assert response.status_code == 400
    assert "邀请码" in response.get_json()["error"]


def test_milestone_timestamps_are_beijing_time(client):
    state = post(client, "/api/invite", {"code": INVITE_CODE}).get_json()
    assert datetime.fromtimestamp(state["drawAt"] / 1000, timezone.utc) == datetime(
        2026, 12, 21, 12, 0, tzinfo=timezone.utc
    )
    assert datetime.fromtimestamp(state["revealAt"] / 1000, timezone.utc) == datetime(
        2026, 12, 24, 12, 0, tzinfo=timezone.utc
    )
    assert datetime.fromtimestamp(state["finaleAt"] / 1000, timezone.utc) == datetime(
        2026, 12, 24, 16, 0, tzinfo=timezone.utc
    )
    assert state["drawAt"] == tree_pair.DRAW_AT
    assert state["revealAt"] == tree_pair.REVEAL_AT
    assert state["finaleAt"] == tree_pair.FINALE_AT
    assert 1_700_000_000_000 < state["now"] < 4_000_000_000_000


def test_api_responses_are_not_cached(client):
    response = client.get("/api/state")
    assert "no-store" in response.headers["Cache-Control"]
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_index_and_static(app, public_dir):
    app.config["TREE_PUBLIC"] = str(public_dir)
    index = app.test_client().get("/")
    assert index.status_code == 200
    assert "树" in index.get_data(as_text=True)
    assert "no-store" in index.headers["Cache-Control"]

    static = app.test_client().get("/static/app.js")
    assert static.status_code == 200
    assert "tree" in static.get_data(as_text=True)


def test_index_missing_public_dir_is_404(app):
    app.config["TREE_PUBLIC"] = str(Path(app.config["TREE_DATA"]) / "no-such-dir")
    response = app.test_client().get("/")
    assert response.status_code == 404
    assert "error" in response.get_json()
