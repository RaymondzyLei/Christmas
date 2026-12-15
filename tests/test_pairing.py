"""守护精灵：报名、一次性抽签、揭晓与隐私边界。"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import tree_pair
from conftest import db_rows, invite, joined_client, post, register


def sign_up(client):
    response = post(client, "/api/pair", {"joined": True})
    assert response.status_code == 200, response.get_json()
    return response.get_json()


def test_signup_phase_before_draw(app):
    client = joined_client(app, "小明")
    state = sign_up(client)
    assert state["pair"]["phase"] == "signup"
    assert state["pair"]["count"] == 1
    assert state["pair"]["alias"] is None
    assert state["pair"]["target"] is None
    assert state["me"]["joined"] is True


def test_signup_can_be_withdrawn(app):
    client = joined_client(app, "小明")
    sign_up(client)
    state = post(client, "/api/pair", {"joined": False}).get_json()
    assert state["me"]["joined"] is False
    assert state["pair"]["count"] == 0


def test_signup_requires_identity(app):
    client = app.test_client()
    invite(client)
    response = post(client, "/api/pair", {"joined": True})
    assert response.status_code == 401


def test_short_when_nobody_joins(app, clock):
    client = joined_client(app, "小明")
    clock.set(tree_pair.DRAW_AT + 1000)
    state = client.get("/api/state").get_json()
    assert state["pair"]["phase"] == "short"
    assert state["pair"]["alias"] is None
    assert state["pair"]["target"] is None
    assert state["pair"]["count"] == 0


def test_short_with_a_single_participant(app, clock):
    client = joined_client(app, "小明")
    sign_up(client)
    clock.set(tree_pair.DRAW_AT + 1000)
    state = client.get("/api/state").get_json()
    assert state["pair"]["phase"] == "short"
    assert state["pair"]["count"] == 1
    assert state["pair"]["alias"] is None


def test_draw_hides_real_names_until_reveal(app, clock):
    clients = {name: joined_client(app, name) for name in ("小明", "小红", "小刚")}
    for client in clients.values():
        sign_up(client)

    clock.set(tree_pair.DRAW_AT + 1000)
    for client in clients.values():
        state = client.get("/api/state").get_json()
        pair = state["pair"]
        assert pair["phase"] == "secret"
        assert pair["count"] == 3
        assert pair["alias"] in tree_pair.ALIASES
        assert pair["target"] is None

    # 代号各不相同，且不能出现真实昵称
    aliases = {client.get("/api/state").get_json()["pair"]["alias"] for client in clients.values()}
    assert len(aliases) == 3
    for name in ("小明", "小红", "小刚"):
        assert name not in aliases


def test_draw_never_pairs_people_with_themselves(app, clock):
    names = ("小明", "小红", "小刚", "小美", "小刚爸")
    clients = {name: joined_client(app, name) for name in names}
    for client in clients.values():
        sign_up(client)

    clock.set(tree_pair.DRAW_AT + 1000)
    clients["小明"].get("/api/state")

    rows = db_rows(app, "SELECT person_id, target_id FROM pairings")
    assert len(rows) == len(names)
    assert all(row["person_id"] != row["target_id"] for row in rows)
    assert len({row["target_id"] for row in rows}) == len(names)


def test_draw_is_persistent_and_not_redrawn(app, clock):
    clients = {name: joined_client(app, name) for name in ("小明", "小红")}
    for client in clients.values():
        sign_up(client)

    clock.set(tree_pair.DRAW_AT + 1000)
    first = clients["小明"].get("/api/state").get_json()["pair"]["alias"]
    for _ in range(5):
        assert clients["小明"].get("/api/state").get_json()["pair"]["alias"] == first
    assert len(db_rows(app, "SELECT person_id FROM pairings")) == 2


def test_signup_is_closed_after_the_draw(app, clock):
    client = joined_client(app, "小明")
    sign_up(client)
    clock.set(tree_pair.DRAW_AT + 1000)
    client.get("/api/state")

    response = post(client, "/api/pair", {"joined": True})
    assert response.status_code == 403
    assert "截止" in response.get_json()["error"]


def test_non_participant_sees_no_pairing(app, clock):
    joined = joined_client(app, "小明")
    other_joined = joined_client(app, "小红")
    spectator = joined_client(app, "小刚")
    sign_up(joined)
    sign_up(other_joined)
    clock.set(tree_pair.DRAW_AT + 1000)

    state = spectator.get("/api/state").get_json()
    assert state["pair"]["phase"] == "secret"
    assert state["pair"]["alias"] is None
    assert state["pair"]["target"] is None
    assert state["me"]["joined"] is False


def test_reveal_returns_target_name(app, clock):
    names = ("小明", "小红", "小刚")
    clients = {name: joined_client(app, name) for name in names}
    for client in clients.values():
        sign_up(client)

    clock.set(tree_pair.DRAW_AT + 1000)
    clients["小明"].get("/api/state")

    clock.set(tree_pair.REVEAL_AT + 1000)
    revealed = clients["小明"].get("/api/state").get_json()
    assert revealed["pair"]["phase"] == "revealed"
    assert revealed["pair"]["target"] in names
    assert revealed["pair"]["target"] != "小明"

    # 揭晓后目标唯一：每个人的守护对象互不相同
    targets = [clients[name].get("/api/state").get_json()["pair"]["target"] for name in names]
    assert len(set(targets)) == len(names)


def test_other_peoples_pairings_stay_private(app, clock):
    names = ("小明", "小红", "小刚")
    clients = {name: joined_client(app, name) for name in names}
    for client in clients.values():
        sign_up(client)

    clock.set(tree_pair.DRAW_AT + 1000)
    clock.set(tree_pair.REVEAL_AT + 1000)

    states = {name: clients[name].get("/api/state").get_json() for name in names}
    for state in states.values():
        # 每个人只拿到自己的那一份：四个字段，没有别人的配对
        assert set(state["pair"]) == {"phase", "count", "alias", "target"}
        assert state["pair"]["target"] in names

    aliases = {name: state["pair"]["alias"] for name, state in states.items()}
    targets = {name: state["pair"]["target"] for name, state in states.items()}
    assert len(set(aliases.values())) == len(names)
    assert len(set(targets.values())) == len(names)

    # 别人的代号/目标不会出现在我的状态里
    for name, state in states.items():
        for other in names:
            if other == name:
                continue
            assert aliases[other] not in str(state["pair"])
            assert aliases[other] != state["pair"]["alias"]


def test_draw_runs_once_under_concurrency(app, clock):
    clients = [joined_client(app, f"同学{index}") for index in range(6)]
    for client in clients:
        sign_up(client)

    clock.set(tree_pair.DRAW_AT + 1000)

    def read(_):
        return clients[0].get("/api/state").get_json()["pair"]

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(read, range(16)))

    assert len({result["alias"] for result in results}) == 1
    assert len(db_rows(app, "SELECT person_id FROM pairings")) == 6
