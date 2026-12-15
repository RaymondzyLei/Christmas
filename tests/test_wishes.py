"""祝福球：发布、点赞、删除与越权边界。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from app import create_app
from conftest import INVITE_CODE, SECRET, db_rows, invite, joined_client, post, register

import tree_store

LEGACY_SCHEMA = """
CREATE TABLE people (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL UNIQUE,
    recovery    TEXT    NOT NULL,
    pair_joined INTEGER NOT NULL DEFAULT 0,
    created_at  INTEGER NOT NULL
);

CREATE TABLE wishes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id  INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    name       TEXT    NOT NULL,
    text       TEXT    NOT NULL,
    color      TEXT    NOT NULL,
    created_at INTEGER NOT NULL
);
"""


def test_create_wish(app):
    client = joined_client(app, "小明")
    state = post(client, "/api/wishes", {"text": "愿大家平安夜有热可可", "color": "gold"}).get_json()
    assert len(state["wishes"]) == 1
    wish = state["wishes"][0]
    assert wish["name"] == "小明"
    assert wish["text"] == "愿大家平安夜有热可可"
    assert wish["color"] == "gold"
    assert wish["likes"] == 0
    assert wish["liked"] is False
    assert isinstance(wish["id"], int)


def test_wishes_are_newest_first(app):
    client = joined_client(app, "小明")
    post(client, "/api/wishes", {"text": "第一条", "color": "red"})
    post(client, "/api/wishes", {"text": "第二条", "color": "blue"})
    state = post(client, "/api/wishes", {"text": "第三条", "color": "green"}).get_json()
    assert [w["text"] for w in state["wishes"]] == ["第三条", "第二条", "第一条"]


def test_wish_requires_identity(app):
    client = app.test_client()
    invite(client)
    response = post(client, "/api/wishes", {"text": "没有身份", "color": "red"})
    assert response.status_code == 401
    assert "身份" in response.get_json()["error"]


def test_wish_text_boundaries(app):
    client = joined_client(app, "小明")
    assert post(client, "/api/wishes", {"text": "好", "color": "red"}).status_code == 200
    assert post(client, "/api/wishes", {"text": "字" * 120, "color": "red"}).status_code == 200

    too_long = post(client, "/api/wishes", {"text": "字" * 121, "color": "red"})
    assert too_long.status_code == 400
    assert "120" in too_long.get_json()["error"]

    empty = post(client, "/api/wishes", {"text": "   ", "color": "red"})
    assert empty.status_code == 400


def test_wish_color_must_be_known(app):
    client = joined_client(app, "小明")
    response = post(client, "/api/wishes", {"text": "颜色不对", "color": "rainbow"})
    assert response.status_code == 400
    assert "颜色" in response.get_json()["error"]


def test_like_is_counted_per_person(app):
    author = joined_client(app, "小明")
    wish_id = post(author, "/api/wishes", {"text": "来点赞", "color": "pink"}).get_json()["wishes"][0]["id"]

    fan = joined_client(app, "小红")
    state = post(fan, f"/api/wishes/{wish_id}/like", {"liked": True}).get_json()
    assert state["wishes"][0]["likes"] == 1
    assert state["wishes"][0]["liked"] is True

    # 点赞人对自己的视角仍然是 liked=True，作者看到的是 liked=False
    author_state = author.get("/api/state").get_json()
    assert author_state["wishes"][0]["likes"] == 1
    assert author_state["wishes"][0]["liked"] is False

    # 重复点赞不会重复计数
    state = post(fan, f"/api/wishes/{wish_id}/like", {"liked": True}).get_json()
    assert state["wishes"][0]["likes"] == 1

    # 取消点赞
    state = post(fan, f"/api/wishes/{wish_id}/like", {"liked": False}).get_json()
    assert state["wishes"][0]["likes"] == 0
    assert state["wishes"][0]["liked"] is False


def test_like_rejects_non_boolean(app):
    client = joined_client(app, "小明")
    wish_id = post(client, "/api/wishes", {"text": "点赞", "color": "red"}).get_json()["wishes"][0]["id"]
    response = post(client, f"/api/wishes/{wish_id}/like", {"liked": "yes"})
    assert response.status_code == 400


def test_like_unknown_wish(app):
    client = joined_client(app, "小明")
    response = post(client, "/api/wishes/9999/like", {"liked": True})
    assert response.status_code == 404


def test_delete_only_own_wish(app):
    author = joined_client(app, "小明")
    wish_id = post(author, "/api/wishes", {"text": "这是我的", "color": "violet"}).get_json()["wishes"][0]["id"]

    intruder = joined_client(app, "小红")
    response = post(intruder, f"/api/wishes/{wish_id}/delete")
    assert response.status_code == 403
    assert "自己" in response.get_json()["error"]
    assert len(intruder.get("/api/state").get_json()["wishes"]) == 1

    state = post(author, f"/api/wishes/{wish_id}/delete").get_json()
    assert state["wishes"] == []


def test_delete_unknown_wish(app):
    client = joined_client(app, "小明")
    response = post(client, "/api/wishes/4242/delete")
    assert response.status_code == 404


def test_people_lists_unique_participants(app):
    first = joined_client(app, "小明")
    second = joined_client(app, "小红")
    post(first, "/api/wishes", {"text": "祝福一", "color": "red"})
    post(second, "/api/wishes", {"text": "祝福二", "color": "red"})
    post(first, "/api/wishes", {"text": "祝福三", "color": "gold"})

    people = first.get("/api/state").get_json()["people"]
    assert people == ["小明", "小红"]
    assert len(set(people)) == len(people)


def test_replies_are_shared_per_wish_and_identified_by_session(app):
    owner = joined_client(app, "小明")
    friend = joined_client(app, "小红")
    first = post(owner, "/api/wishes", {"text": "去看雪吧", "color": "red"}).get_json()["wishes"][0]
    post(owner, "/api/wishes", {"text": "另一颗球", "color": "blue"})
    path = f"/api/wishes/{first['id']}/replies"
    post(friend, path, {"text": "  明天见  ", "name": "冒名"})
    post(owner, path, {"text": "好呀"})
    visitor = app.test_client()
    invite(visitor)
    replies = visitor.get(path).get_json()
    assert [(r["name"], r["text"]) for r in replies] == [("小明", "好呀"), ("小红", "明天见")]
    assert all(set(r) == {"id", "name", "text"} for r in replies)
    other, wish = visitor.get("/api/state").get_json()["wishes"]
    assert (other["replyCount"], wish["replyCount"], wish["lastReply"]) == (0, 2, replies[0]["id"])
    assert visitor.get(f"/api/wishes/{other['id']}/replies").get_json() == []


def test_reply_permissions_lengths_and_cascade(app):
    owner = joined_client(app, "小明")
    friend = joined_client(app, "小红")
    wish = post(owner, "/api/wishes", {"text": "平安夜", "color": "red"}).get_json()["wishes"][0]
    path = f"/api/wishes/{wish['id']}/replies"
    visitor = app.test_client()
    assert visitor.get(path).status_code == 403
    assert post(visitor, path, {"text": "晚安"}).status_code == 403
    invite(visitor)
    assert post(visitor, path, {"text": "晚安"}).status_code == 401
    for text in [None, "  ", "雪" * 121]:
        assert post(friend, path, {"text": text}).status_code == 400
    reply = post(friend, path, {"text": "雪" * 120}).get_json()[0]
    delete = f"{path}/{reply['id']}/delete"
    assert post(owner, delete).status_code == 403
    assert post(friend, delete).get_json() == []
    assert post(friend, delete).status_code == 404
    post(friend, path, {"text": "圣诞快乐"})
    post(owner, f"/api/wishes/{wish['id']}/delete")
    assert friend.get(path).status_code == 404
    assert post(friend, path, {"text": "迟来的回信"}).status_code == 404
    assert db_rows(app, "SELECT id FROM wish_replies") == []


# --------------------------------------------------------------------------- #
# 手绘挂饰样式
# --------------------------------------------------------------------------- #



def test_wish_accepts_every_known_style(app):
    client = joined_client(app, "小明")
    for style in ("glass", "snow", "stripe", "stars", "ginger", "bell"):
        wish = post(
            client, "/api/wishes", {"text": f"样式{style}", "color": "red", "style": style}
        ).get_json()["wishes"][0]
        assert wish["style"] == style


def test_wish_rejects_unknown_style(app):
    client = joined_client(app, "小明")
    for style in ["rainbow", "", "GLASS", " snow ", None, 1, True, ["glass"]]:
        response = post(client, "/api/wishes", {"text": "样式不对", "color": "red", "style": style})
        assert response.status_code == 400, style
        assert "样式" in response.get_json()["error"]
    # 非法样式不会留下祝福
    assert client.get("/api/state").get_json()["wishes"] == []


def test_wish_style_does_not_break_old_clients(app):
    """旧客户端只传 color，也不该收到多余字段之外的破坏。"""
    client = joined_client(app, "小明")
    state = post(client, "/api/wishes", {"text": "老客户端", "color": "gold"}).get_json()
    wish = state["wishes"][0]
    assert wish["color"] == "gold"
    assert wish["style"] == "glass"
    assert isinstance(wish["slot"], int)
    assert wish["unread"] is False


# --------------------------------------------------------------------------- #
# 挂点（slot）
# --------------------------------------------------------------------------- #


def test_slots_are_compact_and_never_move(app):
    client = joined_client(app, "小明")
    created = [
        post(client, "/api/wishes", {"text": f"祝福{index}", "color": "red"}).get_json()["wishes"][0]
        for index in range(3)
    ]
    assert [wish["slot"] for wish in created] == [0, 1, 2]

    fourth = post(client, "/api/wishes", {"text": "第四个", "color": "red"}).get_json()["wishes"][0]
    assert fourth["slot"] == 3

    # 状态里按时间倒序，但挂点保持创建时的位置，谁也没被挪动
    state = client.get("/api/state").get_json()
    assert [wish["id"] for wish in state["wishes"]] == [wish["id"] for wish in reversed(created + [fourth])]
    assert sorted(wish["slot"] for wish in state["wishes"]) == [0, 1, 2, 3]


def test_deleted_slot_is_reused(app):
    client = joined_client(app, "小明")
    first = post(client, "/api/wishes", {"text": "第一", "color": "red"}).get_json()["wishes"][0]
    second = post(client, "/api/wishes", {"text": "第二", "color": "red"}).get_json()["wishes"][0]
    third = post(client, "/api/wishes", {"text": "第三", "color": "red"}).get_json()["wishes"][0]
    assert [first["slot"], second["slot"], third["slot"]] == [0, 1, 2]

    post(client, f"/api/wishes/{second['id']}/delete")

    reused = post(client, "/api/wishes", {"text": "补位", "color": "red"}).get_json()["wishes"][0]
    assert reused["slot"] == 1
    assert first["slot"] == 0 and third["slot"] == 2
    assert sorted(w["slot"] for w in client.get("/api/state").get_json()["wishes"]) == [0, 1, 2]


def test_concurrent_wishes_get_distinct_slots(app):
    import threading

    errors: list[Exception] = []

    def hang(index: int) -> None:
        try:
            client = joined_client(app, f"同学{index}")
            response = post(client, "/api/wishes", {"text": f"祝福{index}", "color": "red"})
            assert response.status_code == 200
        except Exception as error:  # pragma: no cover - 只在失败时才有内容
            errors.append(error)

    threads = [threading.Thread(target=hang, args=(index,)) for index in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert not errors
    slots = [row["slot"] for row in db_rows(app, "SELECT slot FROM wishes ORDER BY slot")]
    assert slots == list(range(6))


# --------------------------------------------------------------------------- #
# 旧库升级
# --------------------------------------------------------------------------- #


def _wish_by_id(state: dict, wish_id: int) -> dict:
    """从状态里挑出指定的那颗祝福球。"""
    return next(wish for wish in state["wishes"] if wish["id"] == wish_id)


def _legacy_app(tmp_path, clock):
    """造一个没有 style / slot / read_through 的旧数据库，并把它升级起来。"""
    data_dir = tmp_path / "legacy"
    data_dir.mkdir()
    conn = sqlite3.connect(str(data_dir / "tree.db"))
    conn.executescript(LEGACY_SCHEMA)
    conn.execute(
        "INSERT INTO people(id, name, recovery, pair_joined, created_at)"
        " VALUES(1, '小明', 'LEGACYCODE', 0, 0)"
    )
    for index, text in enumerate(["旧祝福一", "旧祝福二", "旧祝福三"]):
        conn.execute(
            "INSERT INTO wishes(person_id, name, text, color, created_at) VALUES(1, '小明', ?, 'red', ?)",
            (text, index),
        )
    conn.commit()
    conn.close()

    application = create_app(
        {
            "TESTING": True,
            "TREE_DATA": str(data_dir),
            "TREE_INVITE": INVITE_CODE,
            "TREE_SECRET": SECRET,
            "TREE_CLOCK": clock,
        }
    )
    return application


def test_legacy_database_gets_slots_and_default_style(tmp_path, clock):
    app = _legacy_app(tmp_path, clock)
    client = app.test_client()
    invite(client)
    register(client, "小红")

    legacy = sorted(client.get("/api/state").get_json()["wishes"], key=lambda wish: wish["id"])
    assert len(legacy) == 3
    # 按 id 升序分配紧凑且唯一的挂点
    assert [wish["slot"] for wish in legacy] == [0, 1, 2]
    assert {wish["style"] for wish in legacy} == {"glass"}
    assert all(wish["unread"] is False for wish in legacy)

    # 迁移之后新挂的祝福接在最后一个空位后面
    fresh = post(client, "/api/wishes", {"text": "新祝福", "color": "blue"}).get_json()["wishes"][0]
    assert fresh["slot"] == 3


def test_migration_is_idempotent_and_keeps_slots(tmp_path, clock):
    app = _legacy_app(tmp_path, clock)
    client = app.test_client()
    invite(client)
    register(client, "小红")
    post(client, "/api/wishes", {"text": "新祝福", "color": "blue"})

    before = sorted(wish["slot"] for wish in client.get("/api/state").get_json()["wishes"])
    assert before == [0, 1, 2, 3]

    # 再次初始化数据库（相当于重启服务）：挂点一个都不能挪
    for _ in range(2):
        conn = tree_store.connect(Path(app.config["TREE_DATA"]) / tree_store.DB_FILENAME)
        try:
            tree_store.init_db(conn)
        finally:
            conn.close()

    after = sorted(wish["slot"] for wish in client.get("/api/state").get_json()["wishes"])
    assert after == before
    rows = db_rows(app, "SELECT id, style, slot, read_through FROM wishes ORDER BY id")
    assert [row["slot"] for row in rows] == [0, 1, 2, 3]
    assert {row["style"] for row in rows} == {"glass"}
    assert {row["read_through"] for row in rows} == {0}


def test_legacy_wish_can_be_marked_read_by_its_author(tmp_path, clock):
    app = _legacy_app(tmp_path, clock)
    client = app.test_client()
    invite(client)
    post(client, "/api/login", {"name": "小明", "recovery": "LEGACYCODE"})

    wish_id = min(wish["id"] for wish in client.get("/api/state").get_json()["wishes"])
    reply_id = post(client, f"/api/wishes/{wish_id}/replies", {"text": "给自己的祝福回信"}).get_json()[0]["id"]
    # 自己回复不算未读
    state = client.get("/api/state").get_json()
    assert _wish_by_id(state, wish_id)["unread"] is False
    assert post(client, f"/api/wishes/{wish_id}/read", {"through": reply_id}).get_json() == {
        "unread": False
    }


# --------------------------------------------------------------------------- #
# 未读标记
# --------------------------------------------------------------------------- #


def test_unread_only_belongs_to_the_author(app):
    author = joined_client(app, "小明")
    friend = joined_client(app, "小红")
    watcher = joined_client(app, "小刚")
    wish_id = post(author, "/api/wishes", {"text": "来看我", "color": "red"}).get_json()["wishes"][0]["id"]

    post(friend, f"/api/wishes/{wish_id}/replies", {"text": "在的"})

    # 只有作者看到未读
    assert author.get("/api/state").get_json()["wishes"][0]["unread"] is True
    # 别人看同一颗球永远是已读
    assert friend.get("/api/state").get_json()["wishes"][0]["unread"] is False
    assert watcher.get("/api/state").get_json()["wishes"][0]["unread"] is False


def test_own_reply_does_not_create_unread(app):
    author = joined_client(app, "小明")
    wish_id = post(author, "/api/wishes", {"text": "自言自语", "color": "red"}).get_json()["wishes"][0]["id"]

    post(author, f"/api/wishes/{wish_id}/replies", {"text": "自己回自己"})
    assert author.get("/api/state").get_json()["wishes"][0]["unread"] is False


def test_read_marks_progress_and_reports_unread(app):
    author = joined_client(app, "小明")
    friend = joined_client(app, "小红")
    wish_id = post(author, "/api/wishes", {"text": "读我", "color": "red"}).get_json()["wishes"][0]["id"]
    reply_id = post(friend, f"/api/wishes/{wish_id}/replies", {"text": "第一条回复"}).get_json()[0]["id"]

    response = post(author, f"/api/wishes/{wish_id}/read", {"through": reply_id})
    assert response.status_code == 200
    assert response.get_json() == {"unread": False}
    assert author.get("/api/state").get_json()["wishes"][0]["unread"] is False
    # 标记已读不影响别人
    assert friend.get("/api/state").get_json()["wishes"][0]["unread"] is False


def test_read_does_not_mark_newer_replies(app):
    author = joined_client(app, "小明")
    friend = joined_client(app, "小红")
    wish_id = post(author, "/api/wishes", {"text": "读我", "color": "red"}).get_json()["wishes"][0]["id"]
    first = post(friend, f"/api/wishes/{wish_id}/replies", {"text": "第一条"}).get_json()[0]["id"]
    second = post(friend, f"/api/wishes/{wish_id}/replies", {"text": "第二条"}).get_json()[0]["id"]

    # 只读到第一条，第二条仍然算未读
    assert post(author, f"/api/wishes/{wish_id}/read", {"through": first}).get_json() == {"unread": True}
    assert author.get("/api/state").get_json()["wishes"][0]["unread"] is True
    assert post(author, f"/api/wishes/{wish_id}/read", {"through": second}).get_json() == {"unread": False}


def test_read_cursor_never_moves_backwards(app):
    author = joined_client(app, "小明")
    friend = joined_client(app, "小红")
    wish_id = post(author, "/api/wishes", {"text": "读我", "color": "red"}).get_json()["wishes"][0]["id"]
    first = post(friend, f"/api/wishes/{wish_id}/replies", {"text": "第一条"}).get_json()[0]["id"]
    second = post(friend, f"/api/wishes/{wish_id}/replies", {"text": "第二条"}).get_json()[0]["id"]

    assert post(author, f"/api/wishes/{wish_id}/read", {"through": second}).get_json() == {"unread": False}
    # 用更早的回复请求也不会把阅读进度退回去
    assert post(author, f"/api/wishes/{wish_id}/read", {"through": first}).get_json() == {"unread": False}
    row = db_rows(app, "SELECT read_through FROM wishes WHERE id=?", (wish_id,))[0]
    assert row["read_through"] == second


def test_new_reply_after_read_turns_unread_on_again(app):
    author = joined_client(app, "小明")
    friend = joined_client(app, "小红")
    wish_id = post(author, "/api/wishes", {"text": "读我", "color": "red"}).get_json()["wishes"][0]["id"]
    first = post(friend, f"/api/wishes/{wish_id}/replies", {"text": "第一条"}).get_json()[0]["id"]
    post(author, f"/api/wishes/{wish_id}/read", {"through": first})
    assert author.get("/api/state").get_json()["wishes"][0]["unread"] is False

    post(friend, f"/api/wishes/{wish_id}/replies", {"text": "又有新消息"})
    assert author.get("/api/state").get_json()["wishes"][0]["unread"] is True


def test_unread_is_shared_across_sessions(app):
    client = joined_client(app, "小明")
    recovery = client.get("/api/state").get_json()["me"]["recovery"]
    wish_id = post(client, "/api/wishes", {"text": "跨会话", "color": "red"}).get_json()["wishes"][0]["id"]

    friend = joined_client(app, "小红")
    reply_id = post(friend, f"/api/wishes/{wish_id}/replies", {"text": "在吗"}).get_json()[0]["id"]

    # 同一台设备的另一个会话登录同一个人，未读状态是共享的
    second = app.test_client()
    invite(second)
    post(second, "/api/login", {"name": "小明", "recovery": recovery})
    assert second.get("/api/state").get_json()["wishes"][0]["unread"] is True

    # 在一个会话里标记已读，另一个会话立刻同步
    assert post(second, f"/api/wishes/{wish_id}/read", {"through": reply_id}).get_json() == {
        "unread": False
    }
    assert client.get("/api/state").get_json()["wishes"][0]["unread"] is False


def test_only_the_author_can_mark_read(app):
    author = joined_client(app, "小明")
    friend = joined_client(app, "小红")
    wish_id = post(author, "/api/wishes", {"text": "我的", "color": "red"}).get_json()["wishes"][0]["id"]
    reply_id = post(friend, f"/api/wishes/{wish_id}/replies", {"text": "你好"}).get_json()[0]["id"]

    intruder = post(friend, f"/api/wishes/{wish_id}/read", {"through": reply_id})
    assert intruder.status_code == 403
    assert "自己" in intruder.get_json()["error"]

    visitor = app.test_client()
    assert post(visitor, f"/api/wishes/{wish_id}/read", {"through": reply_id}).status_code == 403
    invite(visitor)
    assert post(visitor, f"/api/wishes/{wish_id}/read", {"through": reply_id}).status_code == 401

    # 越权请求不会动到阅读进度
    assert db_rows(app, "SELECT read_through FROM wishes WHERE id=?", (wish_id,))[0]["read_through"] == 0


def test_read_rejects_invalid_payloads(app):
    author = joined_client(app, "小明")
    friend = joined_client(app, "小红")
    wish_id = post(author, "/api/wishes", {"text": "我的", "color": "red"}).get_json()["wishes"][0]["id"]
    reply_id = post(friend, f"/api/wishes/{wish_id}/replies", {"text": "你好"}).get_json()[0]["id"]

    for payload in [
        {},
        {"through": 0},
        {"through": -1},
        {"through": 2**63},
        {"through": "1"},
        {"through": 1.5},
        {"through": True},
        {"through": None},
    ]:
        response = post(author, f"/api/wishes/{wish_id}/read", payload)
        assert response.status_code == 400, payload

    # 不属于这条祝福的回复 id 不算数
    other_id = post(author, "/api/wishes", {"text": "另一条", "color": "blue"}).get_json()["wishes"][0]["id"]
    other_reply = post(friend, f"/api/wishes/{other_id}/replies", {"text": "别处的回复"}).get_json()[0]["id"]
    assert post(author, f"/api/wishes/{wish_id}/read", {"through": other_reply}).status_code == 404
    assert post(author, f"/api/wishes/{wish_id}/read", {"through": reply_id + 9999}).status_code == 404
    assert post(author, "/api/wishes/9999/read", {"through": reply_id}).status_code == 404

    # 上面这些请求都没有推进阅读进度
    assert db_rows(app, "SELECT read_through FROM wishes WHERE id=?", (wish_id,))[0]["read_through"] == 0
