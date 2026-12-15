"""《我们的圣诞树》后端的持久化层（SQLite）。

- 使用 WAL 模式，写操作走 ``BEGIN IMMEDIATE`` 事务，串行化并发写入。
- 会话存在 ``sessions`` 表：浏览器只拿到一个随机的 session id，真实状态在服务端。
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS people (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL UNIQUE,
    recovery    TEXT    NOT NULL,
    pair_joined INTEGER NOT NULL DEFAULT 0,
    created_at  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    id         TEXT    PRIMARY KEY,
    person_id  INTEGER REFERENCES people(id) ON DELETE CASCADE,
    invited    INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_person ON sessions(person_id);

CREATE TABLE IF NOT EXISTS wishes (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id    INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    name         TEXT    NOT NULL,
    text         TEXT    NOT NULL,
    color        TEXT    NOT NULL,
    style        TEXT    NOT NULL DEFAULT 'glass',
    slot         INTEGER,
    read_through INTEGER NOT NULL DEFAULT 0,
    created_at   INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_wishes_person ON wishes(person_id);

CREATE TABLE IF NOT EXISTS wish_likes (
    wish_id    INTEGER NOT NULL REFERENCES wishes(id) ON DELETE CASCADE,
    person_id  INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    created_at INTEGER NOT NULL,
    PRIMARY KEY (wish_id, person_id)
);

CREATE TABLE IF NOT EXISTS wish_replies (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    wish_id    INTEGER NOT NULL REFERENCES wishes(id) ON DELETE CASCADE,
    person_id  INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    text       TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_replies_wish ON wish_replies(wish_id, id);

CREATE TABLE IF NOT EXISTS photos (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id  INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    name       TEXT    NOT NULL,
    caption    TEXT    NOT NULL DEFAULT '',
    file       TEXT    NOT NULL,
    thumb      TEXT    NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_photos_person ON photos(person_id);

CREATE TABLE IF NOT EXISTS pairings (
    person_id INTEGER PRIMARY KEY REFERENCES people(id) ON DELETE CASCADE,
    target_id INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    alias     TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

DB_FILENAME = "tree.db"

# 手绘挂饰的样式；``glass`` 是旧版默认（玻璃球）。
WISH_STYLES = ("glass", "snow", "stripe", "stars", "ginger", "bell")
DEFAULT_WISH_STYLE = "glass"


def connect(db_path: Path) -> sqlite3.Connection:
    """打开一个配置好并发参数的连接（调用方负责关闭）。"""
    conn = sqlite3.connect(str(db_path), timeout=15.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=15000")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    """幂等建表并升级旧库。"""
    conn.executescript(SCHEMA)
    with transaction(conn):
        _upgrade_wishes(conn)


def _upgrade_wishes(conn: sqlite3.Connection) -> None:
    """旧祝福按发布时间分配挂点；以后重启不重排。"""
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(wishes)")}
    if "style" not in columns:
        conn.execute(
            f"ALTER TABLE wishes ADD COLUMN style TEXT NOT NULL DEFAULT '{DEFAULT_WISH_STYLE}'"
        )
    if "read_through" not in columns:
        conn.execute("ALTER TABLE wishes ADD COLUMN read_through INTEGER NOT NULL DEFAULT 0")
    if "slot" not in columns:
        conn.execute("ALTER TABLE wishes ADD COLUMN slot INTEGER")
        ids = conn.execute("SELECT id FROM wishes ORDER BY id").fetchall()
        conn.executemany(
            "UPDATE wishes SET slot=? WHERE id=?",
            ((slot, row["id"]) for slot, row in enumerate(ids)),
        )

    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_wishes_slot ON wishes(slot)")


def next_free_slot(conn: sqlite3.Connection) -> int:
    """最小的空闲挂点编号（从 0 起）。

    删除祝福后空出来的挂点会立刻回到候选池里，所以挂点数量不限、也不会越挂越散。
    调用方需要自己握着写事务（``BEGIN IMMEDIATE``），否则并发写入可能抢到同一个挂点。
    """
    row = conn.execute(
        "SELECT MIN(c.candidate) FROM ("
        "  SELECT 0 AS candidate"
        "  UNION ALL SELECT slot + 1 FROM wishes WHERE slot IS NOT NULL"
        ") c LEFT JOIN wishes w ON w.slot = c.candidate"
        " WHERE w.id IS NULL"
    ).fetchone()
    return row[0]


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """写事务：``BEGIN IMMEDIATE`` 立刻拿到写锁，避免并发写入互相覆盖。"""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def meta_get(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def meta_set(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO meta(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )


def count_participants(conn: sqlite3.Connection) -> int:
    """参与过祝福 / 照片 / 守护精灵报名的去重人数。"""
    row = conn.execute(
        "SELECT COUNT(*) FROM ("
        "  SELECT person_id FROM wishes GROUP BY person_id"
        "  UNION SELECT person_id FROM photos GROUP BY person_id"
        "  UNION SELECT id FROM people WHERE pair_joined=1"
        ")"
    ).fetchone()
    return int(row[0])
