"""《我们的圣诞树》后端。

单页前端放在 ``public/`` 下，接口统一挂在 ``/api/`` 前缀，前端用相对路径
``./api/...`` 调用即可（Caddy 负责剥掉 ``/christmas`` 前缀）。

环境变量
--------
TREE_DATA     数据目录，默认 ``instance``
TREE_INVITE   邀请码，必须设置，否则谁也进不来
TREE_PREFIX   Cookie 路径，默认 ``/``，部署在子路径时设为 ``/christmas``
TREE_SECRET   会话签名密钥（持久），未设置时在数据目录生成并复用
TREE_SECURE   设为 1 时给 Cookie 加 Secure
"""

from __future__ import annotations

import os
import secrets
import time
from datetime import timedelta
from pathlib import Path

from flask import (
    Flask,
    current_app,
    g,
    jsonify,
    request,
    send_file,
    send_from_directory,
    session,
)
from werkzeug.exceptions import HTTPException

import tree_media
import tree_pair
import tree_security
import tree_store

WISH_COLORS = ("red", "gold", "blue", "pink", "green", "violet")

MAX_NAME_LEN = 12
MAX_WISH_LEN = 120
MAX_CAPTION_LEN = 80
MAX_UPLOAD_BYTES = 8 * 1024 * 1024
SESSION_COOKIE_NAME = "tree_session"

SECRET_FILE_NAME = ".tree_secret"


class ApiError(Exception):
    """业务错误：直接变成带中文说明的 4xx JSON。"""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


# --------------------------------------------------------------------------- #
# 基础配置
# --------------------------------------------------------------------------- #


def _default_clock() -> int:
    """当前时间（毫秒）。测试可以替换成可控时钟。"""
    return int(time.time() * 1000)


def _normalize_prefix(prefix: str) -> str:
    prefix = (prefix or "/").strip()
    if not prefix.startswith("/"):
        prefix = "/" + prefix
    prefix = prefix.rstrip("/")
    return prefix or "/"


def _truthy(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _load_or_create_secret(data_dir: Path) -> str:
    """没有配置 TREE_SECRET 时，在数据目录里放一个持久化的随机密钥。"""
    path = data_dir / SECRET_FILE_NAME
    try:
        existing = path.read_text(encoding="utf-8").strip()
        if existing:
            return existing
    except OSError:
        pass

    secret = secrets.token_hex(32)
    path.write_text(secret, encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return secret


def create_app(test_config: dict | None = None) -> Flask:
    """应用工厂。"""
    # 静态资源由 /static/<path> 自己映射到 public/static/，关掉 Flask 内置的那条
    app = Flask(__name__, static_folder=None)

    app.config.update(
        TREE_DATA=os.environ.get("TREE_DATA") or app.instance_path,
        TREE_INVITE=os.environ.get("TREE_INVITE"),
        TREE_PREFIX=os.environ.get("TREE_PREFIX") or "/",
        TREE_SECRET=os.environ.get("TREE_SECRET"),
        TREE_SECURE=os.environ.get("TREE_SECURE", ""),
        TREE_THRESHOLD=int(os.environ.get("TREE_THRESHOLD") or 20),
        TREE_PUBLIC=os.environ.get("TREE_PUBLIC") or str(Path(app.root_path) / "public"),
        TREE_CLOCK=_default_clock,
        MAX_CONTENT_LENGTH=MAX_UPLOAD_BYTES,
    )
    if test_config:
        app.config.update(test_config)

    invite = (app.config.get("TREE_INVITE") or "").strip()
    if not invite:
        raise RuntimeError(
            "必须设置环境变量 TREE_INVITE（邀请码）。没有邀请码就没有人能进门，"
            "所以这里直接拒绝启动。"
        )
    app.config["TREE_INVITE"] = invite

    data_dir = Path(str(app.config["TREE_DATA"])).expanduser().resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    photos_dir = data_dir / "photos"
    photos_dir.mkdir(parents=True, exist_ok=True)
    app.config["TREE_DATA"] = str(data_dir)

    secret = (app.config.get("TREE_SECRET") or "").strip()
    if not secret:
        secret = _load_or_create_secret(data_dir)

    prefix = _normalize_prefix(app.config.get("TREE_PREFIX") or "/")

    app.config.update(
        SECRET_KEY=secret,
        SESSION_COOKIE_NAME=SESSION_COOKIE_NAME,
        SESSION_COOKIE_PATH=prefix,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=_truthy(app.config.get("TREE_SECURE")),
        SESSION_REFRESH_EACH_REQUEST=False,
        PERMANENT_SESSION_LIFETIME=timedelta(days=180),
    )
    app.json.ensure_ascii = False
    app.json.sort_keys = False

    db_path = data_dir / tree_store.DB_FILENAME
    conn = tree_store.connect(db_path)
    try:
        tree_store.init_db(conn)
    finally:
        conn.close()

    _register_hooks(app)
    _register_routes(app)
    return app


# --------------------------------------------------------------------------- #
# 请求 / 会话基础设施
# --------------------------------------------------------------------------- #


def get_db():
    """每个请求一个数据库连接。"""
    if "db" not in g:
        g.db = tree_store.connect(Path(current_app.config["TREE_DATA"]) / tree_store.DB_FILENAME)
    return g.db


def now_ms() -> int:
    return int(current_app.config["TREE_CLOCK"]())


def _load_session_row(conn):
    sid = session.get("sid")
    if not sid:
        return None
    return conn.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()



def _start_session(conn, now: int, invited: bool = False, person_id: int | None = None) -> str:
    """开一个全新的服务端会话，并把它写进签名 Cookie。"""
    sid = secrets.token_urlsafe(24)
    conn.execute(
        "INSERT INTO sessions(id, person_id, invited, created_at, updated_at) VALUES(?, ?, ?, ?, ?)",
        (sid, person_id, 1 if invited else 0, now, now),
    )
    session.clear()
    session["sid"] = sid
    session.permanent = True
    return sid


def _bind_person(conn, sid: str, person_id: int, now: int) -> None:
    conn.execute(
        "UPDATE sessions SET person_id=?, updated_at=? WHERE id=?",
        (person_id, now, sid),
    )


def _require_invited(conn):
    row = _load_session_row(conn)
    if not row or not row["invited"]:
        raise ApiError(403, "还没有拿到邀请码，请先向同学要一个再进来")
    return row


def _require_person(conn):
    """需要 me 的接口：必须既被邀请，又已经注册/登录。"""
    row = _require_invited(conn)
    person = None
    if row["person_id"]:
        person = conn.execute("SELECT * FROM people WHERE id=?", (row["person_id"],)).fetchone()
    if not person:
        raise ApiError(401, "先注册或登录一下你的身份吧")
    return person


def _json_body() -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError(400, "请求内容格式有误")
    return data


def _message_text(body: dict, label: str) -> str:
    text = body.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ApiError(400, f"{label}不能为空")
    text = text.strip()
    if len(text) > MAX_WISH_LEN:
        raise ApiError(400, f"{label}最多 {MAX_WISH_LEN} 个字")
    return text


def _wish_style(body: dict) -> str:
    """手绘挂饰的样式；不传就是旧版的玻璃球。"""
    if "style" not in body:
        return tree_store.DEFAULT_WISH_STYLE
    style = body.get("style")
    if not isinstance(style, str) or style not in tree_store.WISH_STYLES:
        raise ApiError(400, "请挑一种挂饰的样式")
    return style


def _require_wish(conn, wish_id: int):
    wish = conn.execute("SELECT person_id, read_through FROM wishes WHERE id=?", (wish_id,)).fetchone()
    if not wish:
        raise ApiError(404, "这条祝福已经不在树上了")
    return wish


def _replies(conn, wish_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT r.id, p.name, r.text FROM wish_replies r JOIN people p ON p.id=r.person_id "
        "WHERE r.wish_id=? ORDER BY r.id DESC", (wish_id,)
    )
    return [dict(row) for row in rows]


# --------------------------------------------------------------------------- #
# 状态
# --------------------------------------------------------------------------- #

PEOPLE_QUERY = """
SELECT p.name
FROM people p
JOIN (
    SELECT person_id, MIN(created_at) AS t FROM wishes GROUP BY person_id
    UNION ALL
    SELECT person_id, MIN(created_at) FROM photos GROUP BY person_id
    UNION ALL
    SELECT id, MIN(created_at) FROM people WHERE pair_joined = 1 GROUP BY id
) a ON a.person_id = p.id
GROUP BY p.id
ORDER BY MIN(a.t), p.id
"""


def _pair_view(conn, person, now: int) -> dict:
    """只返回「我自己」的配对信息，别人的配对永远不会出现在响应里。"""
    drawn = tree_store.meta_get(conn, "pair_drawn") == "1"
    short = tree_store.meta_get(conn, "pair_short") == "1"

    if drawn:
        count = int(tree_store.meta_get(conn, "pair_count") or 0)
    else:
        count = int(
            conn.execute("SELECT COUNT(*) FROM people WHERE pair_joined=1").fetchone()[0]
        )

    phase = tree_pair.phase_for(drawn, short, now)
    alias = None
    target = None

    if person is not None and person["pair_joined"] and drawn and not short:
        row = conn.execute(
            "SELECT target_id, alias FROM pairings WHERE person_id=?", (person["id"],)
        ).fetchone()
        if row:
            alias = row["alias"]
            if phase == tree_pair.PHASE_REVEALED:
                target_row = conn.execute(
                    "SELECT name FROM people WHERE id=?", (row["target_id"],)
                ).fetchone()
                target = target_row["name"] if target_row else None

    return {"phase": phase, "count": count, "alias": alias, "target": target}


def build_state(conn, now: int) -> dict:
    """当前会话看到的完整状态；没被邀请时只有 ``{"invited": false}``。"""
    session_row = _load_session_row(conn)
    if not session_row or not session_row["invited"]:
        return {"invited": False}

    _maybe_finale(conn, now)

    person = None
    if session_row["person_id"]:
        person = conn.execute(
            "SELECT * FROM people WHERE id=?", (session_row["person_id"],)
        ).fetchone()

    me = None
    if person:
        me = {
            "name": person["name"],
            "recovery": person["recovery"],
            "joined": bool(person["pair_joined"]),
        }

    person_id = person["id"] if person else 0
    wishes = [
        {
            "id": row["id"],
            "name": row["name"],
            "text": row["text"],
            "color": row["color"],
            "style": row["style"],
            "slot": row["slot"],
            "likes": int(row["likes"]),
            "liked": bool(row["liked"]),
            "replyCount": row["reply_count"],
            "lastReply": row["last_reply"],
            "unread": bool(row["unread"]),
        }
        for row in conn.execute(
            "SELECT w.id, w.name, w.text, w.color, w.style, w.slot,"
            " (SELECT COUNT(*) FROM wish_replies r WHERE r.wish_id=w.id) AS reply_count,"
            " (SELECT MAX(id) FROM wish_replies r WHERE r.wish_id=w.id) AS last_reply,"
            " (SELECT COUNT(*) FROM wish_likes l WHERE l.wish_id = w.id) AS likes,"
            " EXISTS(SELECT 1 FROM wish_likes l2 WHERE l2.wish_id = w.id AND l2.person_id = ?) AS liked,"
            " (w.person_id = ? AND EXISTS("
            "   SELECT 1 FROM wish_replies r2 WHERE r2.wish_id = w.id"
            "   AND r2.person_id <> w.person_id AND r2.id > w.read_through"
            " )) AS unread"
            " FROM wishes w ORDER BY w.id DESC",
            (person_id, person_id),
        )
    ]

    photos = [
        {"id": row["id"], "name": row["name"], "caption": row["caption"]}
        for row in conn.execute("SELECT id, name, caption FROM photos ORDER BY id DESC")
    ]

    people = [row["name"] for row in conn.execute(PEOPLE_QUERY)]

    return {
        "invited": True,
        "invite": current_app.config["TREE_INVITE"],
        "me": me,
        "wishes": wishes,
        "photos": photos,
        "people": people,
        "finale": tree_store.meta_get(conn, "finale") == "1",
        "threshold": int(current_app.config["TREE_THRESHOLD"]),
        "pair": _pair_view(conn, person, now),
        "now": now,
        "drawAt": tree_pair.DRAW_AT,
        "revealAt": tree_pair.REVEAL_AT,
        "finaleAt": tree_pair.FINALE_AT,
    }


# --------------------------------------------------------------------------- #
# 钩子与错误处理
# --------------------------------------------------------------------------- #


def _maybe_finale(conn, now: int) -> None:
    """人数达标或到了圣诞节零点，永久点亮璀璨终局。"""
    if tree_store.meta_get(conn, "finale") == "1":
        return
    threshold = int(current_app.config["TREE_THRESHOLD"])
    if now >= tree_pair.FINALE_AT or tree_store.count_participants(conn) >= threshold:
        with tree_store.transaction(conn):
            tree_store.meta_set(conn, "finale", "1")


def _register_hooks(app: Flask) -> None:
    @app.before_request
    def _csrf_guard():
        """前端所有 POST 都要带 X-Tree: 1，自定义头让跨站表单无法伪造请求。"""
        if request.method == "POST" and request.headers.get("X-Tree") != "1":
            raise ApiError(403, "缺少 X-Tree 请求头，请刷新页面后重试")

    @app.before_request
    def _refresh_flags():
        if request.path.startswith("/api/"):
            conn = get_db()
            now = now_ms()
            tree_pair.ensure_draw(conn, now)

    @app.teardown_appcontext
    def _close_db(_exc):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    @app.after_request
    def _cache_headers(response):
        path = request.path
        if path.startswith("/api/") or path == "/":
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
        if path == "/":
            # Keep the invitation fragment away from third-party analytics injected by proxies.
            response.cache_control.no_transform = True
        elif path.startswith("/static/img/"):
            response.cache_control.max_age = 86400
        if path.startswith("/api/"):
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.errorhandler(ApiError)
    def _handle_api_error(error: ApiError):
        return jsonify(error=error.message), error.status

    @app.errorhandler(HTTPException)
    def _handle_http_error(error: HTTPException):
        status = error.code or 500
        messages = {
            400: "请求内容有问题",
            403: "没有权限做这件事",
            404: "没有找到对应的内容",
            405: "这个请求方式不被允许",
            413: "上传的内容太大了",
            415: "不支持的文件类型",
            422: "请求内容无法处理",
        }
        if status >= 500:
            message = "服务器开小差了，请稍后再试"
        else:
            message = messages.get(status) or "请求出错了"
        return jsonify(error=message), status

    @app.errorhandler(Exception)
    def _handle_unexpected(error: Exception):
        current_app.logger.exception("未处理的异常: %s", error)
        return jsonify(error="服务器开小差了，请稍后再试"), 500


# --------------------------------------------------------------------------- #
# 路由
# --------------------------------------------------------------------------- #


def _register_routes(app: Flask) -> None:

    @app.get("/")
    def index():
        public_dir = Path(current_app.config["TREE_PUBLIC"])
        if not (public_dir / "index.html").is_file():
            raise ApiError(404, "页面还没有准备好")
        return send_from_directory(str(public_dir), "index.html")

    @app.get("/static/<path:filename>")
    def static_files(filename: str):
        static_dir = Path(current_app.config["TREE_PUBLIC"]) / "static"
        return send_from_directory(str(static_dir), filename)

    # ---------------- 状态 ---------------- #

    @app.get("/api/state")
    def api_state():
        conn = get_db()
        return jsonify(build_state(conn, now_ms()))

    # ---------------- 邀请 / 身份 ---------------- #

    @app.post("/api/invite")
    def api_invite():
        body = _json_body()
        code = body.get("code")
        if not isinstance(code, str) or not code.strip():
            raise ApiError(400, "请输入邀请码")
        code = code.strip()
        if not tree_security.secure_equals(code, current_app.config["TREE_INVITE"]):
            raise ApiError(403, "邀请码不正确，再向同学确认一下")
        conn = get_db()
        now = now_ms()
        with tree_store.transaction(conn):
            if not _load_session_row(conn):
                _start_session(conn, now, invited=True)
        return jsonify(build_state(conn, now))

    @app.post("/api/register")
    def api_register():
        conn = get_db()
        now = now_ms()
        session_row = _require_invited(conn)
        body = _json_body()
        name = body.get("name")
        if not isinstance(name, str):
            raise ApiError(400, "请填写昵称")
        name = name.strip()
        if not name:
            raise ApiError(400, "昵称不能为空")
        if len(name) > MAX_NAME_LEN:
            raise ApiError(400, f"昵称最多 {MAX_NAME_LEN} 个字")
        if any(ord(ch) < 32 for ch in name):
            raise ApiError(400, "昵称里不能有换行之类的控制字符")

        with tree_store.transaction(conn):
            if conn.execute("SELECT id FROM people WHERE name=?", (name,)).fetchone():
                raise ApiError(409, "这个昵称已经有人用了，换一个吧")
            recovery = tree_security.generate_recovery_code()
            cursor = conn.execute(
                "INSERT INTO people(name, recovery, pair_joined, created_at) VALUES(?, ?, 0, ?)",
                (name, recovery, now),
            )
            _bind_person(conn, session_row["id"], cursor.lastrowid, now)

        return jsonify(build_state(conn, now))

    @app.post("/api/login")
    def api_login():
        conn = get_db()
        now = now_ms()
        session_row = _require_invited(conn)
        body = _json_body()
        name = body.get("name")
        recovery = body.get("recovery")
        if not isinstance(name, str) or not isinstance(recovery, str):
            raise ApiError(400, "请填写昵称和恢复码")
        name = name.strip()

        person = conn.execute("SELECT * FROM people WHERE name=?", (name,)).fetchone()
        if not person or not tree_security.verify_recovery(person["recovery"], recovery):
            raise ApiError(401, "昵称或恢复码不正确")

        with tree_store.transaction(conn):
            _bind_person(conn, session_row["id"], person["id"], now)
        return jsonify(build_state(conn, now))

    @app.post("/api/logout")
    def api_logout():
        conn = get_db()
        now = now_ms()
        session_row = _load_session_row(conn)
        with tree_store.transaction(conn):
            if session_row and session_row["person_id"]:
                # 全部退出：这个人的所有设备都失效
                conn.execute("DELETE FROM sessions WHERE person_id=?", (session_row["person_id"],))
            if session_row:
                conn.execute("DELETE FROM sessions WHERE id=?", (session_row["id"],))
        session.clear()
        return jsonify({"invited": False})

    # ---------------- 祝福球 ---------------- #

    @app.post("/api/wishes")
    def api_create_wish():
        conn = get_db()
        now = now_ms()
        person = _require_person(conn)
        body = _json_body()

        text = _message_text(body, "祝福")

        color = body.get("color")
        if color not in WISH_COLORS:
            raise ApiError(400, "请挑一种祝福球的颜色")

        style = _wish_style(body)

        with tree_store.transaction(conn):
            # 挂点在同一个写事务里分配，并发挂祝福也不会撞车
            slot = tree_store.next_free_slot(conn)
            conn.execute(
                "INSERT INTO wishes(person_id, name, text, color, style, slot, created_at)"
                " VALUES(?, ?, ?, ?, ?, ?, ?)",
                (person["id"], person["name"], text, color, style, slot, now),
            )
        return jsonify(build_state(conn, now))

    @app.get("/api/wishes/<int:wish_id>/replies")
    def api_replies(wish_id: int):
        conn = get_db()
        _require_invited(conn)
        _require_wish(conn, wish_id)
        return jsonify(_replies(conn, wish_id))

    @app.post("/api/wishes/<int:wish_id>/replies")
    def api_reply(wish_id: int):
        conn = get_db()
        person = _require_person(conn)
        text = _message_text(_json_body(), "回复")
        with tree_store.transaction(conn):
            _require_wish(conn, wish_id)
            conn.execute(
                "INSERT INTO wish_replies(wish_id, person_id, text, created_at) VALUES(?, ?, ?, ?)",
                (wish_id, person["id"], text, now_ms()),
            )
        return jsonify(_replies(conn, wish_id))

    @app.post("/api/wishes/<int:wish_id>/read")
    def api_mark_read(wish_id: int):
        conn = get_db()
        person = _require_person(conn)
        body = _json_body()
        through = body.get("through")
        if type(through) is not int or not 0 < through < 2**63:
            raise ApiError(400, "参数 through 需要是一个正整数的回复 id")

        with tree_store.transaction(conn):
            wish = _require_wish(conn, wish_id)
            if wish["person_id"] != person["id"]:
                raise ApiError(403, "只能标记自己挂上的祝福为已读")
            reply = conn.execute(
                "SELECT id FROM wish_replies WHERE id=? AND wish_id=?", (through, wish_id)
            ).fetchone()
            if not reply:
                raise ApiError(404, "这条回复已经不在了")

            current = wish["read_through"]
            if through > current:
                # 阅读进度只往前走：回退请求不会把已经读过的回复重新变成未读
                conn.execute("UPDATE wishes SET read_through=? WHERE id=?", (through, wish_id))
                current = through
            unread = bool(
                conn.execute(
                    "SELECT EXISTS(SELECT 1 FROM wish_replies r"
                    " WHERE r.wish_id=? AND r.person_id <> ? AND r.id > ?)",
                    (wish_id, person["id"], current),
                ).fetchone()[0]
            )
        return jsonify({"unread": unread})

    @app.post("/api/wishes/<int:wish_id>/replies/<int:reply_id>/delete")
    def api_delete_reply(wish_id: int, reply_id: int):
        conn = get_db()
        person = _require_person(conn)
        with tree_store.transaction(conn):
            reply = conn.execute(
                "SELECT person_id FROM wish_replies WHERE wish_id=? AND id=?", (wish_id, reply_id)
            ).fetchone()
            if not reply:
                raise ApiError(404, "这条回复已经不在了")
            if reply["person_id"] != person["id"]:
                raise ApiError(403, "只能删除自己的回复")
            conn.execute("DELETE FROM wish_replies WHERE id=?", (reply_id,))
        return jsonify(_replies(conn, wish_id))

    @app.post("/api/wishes/<int:wish_id>/like")
    def api_like_wish(wish_id: int):
        conn = get_db()
        now = now_ms()
        person = _require_person(conn)
        body = _json_body()
        liked = body.get("liked")
        if not isinstance(liked, bool):
            raise ApiError(400, "参数 liked 需要是 true 或 false")

        with tree_store.transaction(conn):
            _require_wish(conn, wish_id)
            if liked:
                conn.execute(
                    "INSERT OR IGNORE INTO wish_likes(wish_id, person_id, created_at) VALUES(?, ?, ?)",
                    (wish_id, person["id"], now),
                )
            else:
                conn.execute(
                    "DELETE FROM wish_likes WHERE wish_id=? AND person_id=?",
                    (wish_id, person["id"]),
                )
        return jsonify(build_state(conn, now))

    @app.post("/api/wishes/<int:wish_id>/delete")
    def api_delete_wish(wish_id: int):
        conn = get_db()
        now = now_ms()
        person = _require_person(conn)
        wish = _require_wish(conn, wish_id)
        if wish["person_id"] != person["id"]:
            raise ApiError(403, "只能删除自己挂上的祝福")

        with tree_store.transaction(conn):
            conn.execute("DELETE FROM wishes WHERE id=?", (wish_id,))
        return jsonify(build_state(conn, now))

    # ---------------- 照片墙 ---------------- #

    @app.post("/api/photos")
    def api_upload_photo():
        conn = get_db()
        now = now_ms()
        person = _require_person(conn)

        upload = request.files.get("file")
        if upload is None or not (upload.filename or "").strip():
            raise ApiError(400, "请选择要上传的照片")

        caption = request.form.get("caption", "")
        if not isinstance(caption, str):
            raise ApiError(400, "照片说明格式有误")
        caption = caption.strip()
        if len(caption) > MAX_CAPTION_LEN:
            raise ApiError(400, f"照片说明最多 {MAX_CAPTION_LEN} 个字")

        photos_dir = Path(current_app.config["TREE_DATA"]) / "photos"
        base_name = secrets.token_hex(8)
        try:
            original_name, thumb_name = tree_media.process_upload(upload, photos_dir, base_name)
        except tree_media.ImageError as error:
            raise ApiError(400, str(error)) from error

        try:
            with tree_store.transaction(conn):
                conn.execute(
                    "INSERT INTO photos(person_id, name, caption, file, thumb, created_at)"
                    " VALUES(?, ?, ?, ?, ?, ?)",
                    (person["id"], person["name"], caption, original_name, thumb_name, now),
                )
        except Exception:
            for filename in (original_name, thumb_name):
                try:
                    (photos_dir / filename).unlink()
                except OSError:
                    pass
            raise

        return jsonify(build_state(conn, now))

    @app.get("/api/photos/<int:photo_id>")
    def api_get_photo(photo_id: int):
        conn = get_db()
        _require_invited(conn)
        photo = conn.execute("SELECT * FROM photos WHERE id=?", (photo_id,)).fetchone()
        if not photo:
            raise ApiError(404, "这张照片不在树下了")

        want_thumb = str(request.args.get("thumb", "")).strip().lower() in {"1", "true", "yes"}
        filename = photo["thumb"] if want_thumb else photo["file"]
        path = Path(current_app.config["TREE_DATA"]) / "photos" / filename
        if not path.is_file():
            raise ApiError(404, "这张照片不在树下了")
        return send_file(str(path), mimetype="image/jpeg")

    @app.post("/api/photos/<int:photo_id>/delete")
    def api_delete_photo(photo_id: int):
        conn = get_db()
        now = now_ms()
        person = _require_person(conn)
        photo = conn.execute("SELECT * FROM photos WHERE id=?", (photo_id,)).fetchone()
        if not photo:
            raise ApiError(404, "这张照片不在树下了")
        if photo["person_id"] != person["id"]:
            raise ApiError(403, "只能删除自己上传的照片")

        photos_dir = Path(current_app.config["TREE_DATA"]) / "photos"
        with tree_store.transaction(conn):
            conn.execute("DELETE FROM photos WHERE id=?", (photo_id,))
        for filename in (photo["file"], photo["thumb"]):
            try:
                (photos_dir / filename).unlink()
            except OSError:
                pass
        return jsonify(build_state(conn, now))

    # ---------------- 守护精灵 ---------------- #

    @app.post("/api/pair")
    def api_pair():
        conn = get_db()
        now = now_ms()
        person = _require_person(conn)
        body = _json_body()
        joined = body.get("joined")
        if not isinstance(joined, bool):
            raise ApiError(400, "参数 joined 需要是 true 或 false")

        with tree_store.transaction(conn):
            if now_ms() >= tree_pair.DRAW_AT or tree_store.meta_get(conn, "pair_drawn") == "1":
                raise ApiError(403, "报名已经截止，抽签结果也生成好了")
            conn.execute(
                "UPDATE people SET pair_joined=? WHERE id=?",
                (1 if joined else 0, person["id"]),
            )
        return jsonify(build_state(conn, now))
