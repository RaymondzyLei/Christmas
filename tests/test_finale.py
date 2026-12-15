"""璀璨终局与并发一致性。"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import tree_pair
from conftest import joined_client, post


def test_finale_needs_twenty_people(app):
    clients = [joined_client(app, f"同学{index}") for index in range(19)]
    for client in clients:
        post(client, "/api/wishes", {"text": "祝福", "color": "red"})

    state = clients[0].get("/api/state").get_json()
    assert state["threshold"] == 20
    assert len(state["people"]) == 19
    assert state["finale"] is False

    twentieth = joined_client(app, "第二十位")
    state = post(twentieth, "/api/wishes", {"text": "祝福", "color": "red"}).get_json()
    assert state["finale"] is True
    assert len(state["people"]) == 20


def test_finale_triggers_on_christmas_midnight(app, clock):
    client = joined_client(app, "小明")
    post(client, "/api/wishes", {"text": "祝福", "color": "red"})
    assert client.get("/api/state").get_json()["finale"] is False

    clock.set(tree_pair.FINALE_AT)
    assert client.get("/api/state").get_json()["finale"] is True

    # 璀璨是永久的
    clock.set(tree_pair.FINALE_AT - 10_000)
    assert client.get("/api/state").get_json()["finale"] is True


def test_concurrent_writes_keep_data_consistent(app):
    clients = [joined_client(app, f"同学{index}") for index in range(8)]

    def publish(index):
        response = post(clients[index], "/api/wishes", {"text": f"祝福{index}", "color": "red"})
        assert response.status_code == 200
        return response

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(publish, range(8)))

    state = clients[0].get("/api/state").get_json()
    ids = [wish["id"] for wish in state["wishes"]]
    assert len(ids) == 8
    assert len(set(ids)) == 8
    assert len(state["people"]) == 8


def test_concurrent_likes_are_counted_once(app):
    author = joined_client(app, "小明")
    wish_id = post(author, "/api/wishes", {"text": "祝福", "color": "red"}).get_json()["wishes"][0]["id"]

    fans = [joined_client(app, f"粉丝{index}") for index in range(5)]

    def like(client):
        response = post(client, f"/api/wishes/{wish_id}/like", {"liked": True})
        assert response.status_code == 200
        return response

    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(like, fans))

    state = author.get("/api/state").get_json()
    assert state["wishes"][0]["likes"] == 5
