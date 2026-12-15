"""秘密守护精灵：报名 → 一次性抽签 → 平安夜揭晓。

时间表（北京时间 UTC+8）：
- 2026-12-21 20:00  报名截止并生成抽签结果（持久化，只生成一次）
- 2026-12-24 20:00  公布守护对象的真实昵称
- 2026-12-25 00:00  璀璨终局
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

import tree_store

BEIJING = timezone(timedelta(hours=8), "Asia/Shanghai")

PHASE_SIGNUP = "signup"
PHASE_SECRET = "secret"
PHASE_REVEALED = "revealed"
PHASE_SHORT = "short"


def _ms(moment: datetime) -> int:
    return int(moment.timestamp() * 1000)


DRAW_AT = _ms(datetime(2026, 12, 21, 20, 0, tzinfo=BEIJING))
REVEAL_AT = _ms(datetime(2026, 12, 24, 20, 0, tzinfo=BEIJING))
FINALE_AT = _ms(datetime(2026, 12, 25, 0, 0, tzinfo=BEIJING))

# 代号池：报名者只看到自己要守护的人的代号，看不到真名
ALIASES = (
    "红鼻子鲁道夫", "雪橇驯鹿", "星光小精灵", "糖果拐杖", "姜饼人", "铃铛小鹿",
    "极光使者", "云朵守护者", "暖冬围巾", "脆皮坚果", "棉花糖鹿", "热可可精灵",
    "麋鹿糖霜", "松果信使", "雪绒小熊", "灯串精灵", "南瓜马车", "蜜饯果冻",
    "星星挂饰", "绒布雪人", "冰糖葫芦", "精灵铃铛", "礼盒蝴蝶", "纸星星",
    "极地驯鹿", "拐杖糖霜", "雪夜猫头鹰", "烛台小熊", "姜汁暖手", "雪松精灵",
    "果酱饼干", "铃兰使者", "冬夜火炉", "榛果骑士",
)


def _pick_aliases(count: int) -> list[str]:
    pool = list(ALIASES)
    random.shuffle(pool)
    aliases = pool[:count]
    for index in range(len(aliases), count):
        aliases.append(f"神秘守卫者{index + 1}")
    return aliases


def ensure_draw(conn, now_ms: int) -> None:
    """到点后生成一次抽签结果；重复调用不会重抽。"""
    if now_ms < DRAW_AT:
        return
    if tree_store.meta_get(conn, "pair_drawn") == "1":
        return

    with tree_store.transaction(conn):
        if tree_store.meta_get(conn, "pair_drawn") == "1":
            return

        ids = [row["id"] for row in conn.execute(
            "SELECT id FROM people WHERE pair_joined=1 ORDER BY id"
        )]
        count = len(ids)

        if count < 2:
            # 人数不够，这一轮没有守护对象
            tree_store.meta_set(conn, "pair_short", "1")
        else:
            order = list(ids)
            random.shuffle(order)
            alias_by_target = dict(zip(order, _pick_aliases(count)))
            for index, person_id in enumerate(order):
                # 环式错位：不会守护自己，也不会和别人守护同一个人
                target_id = order[(index + 1) % count]
                conn.execute(
                    "INSERT OR REPLACE INTO pairings(person_id, target_id, alias) VALUES(?, ?, ?)",
                    (person_id, target_id, alias_by_target[target_id]),
                )

        tree_store.meta_set(conn, "pair_count", str(count))
        tree_store.meta_set(conn, "pair_drawn", "1")


def phase_for(drawn: bool, short: bool, now_ms: int) -> str:
    """当前阶段：signup → secret → revealed，人数不足时永久 short。"""
    if not drawn:
        return PHASE_SIGNUP
    if short:
        return PHASE_SHORT
    if now_ms >= REVEAL_AT:
        return PHASE_REVEALED
    return PHASE_SECRET
