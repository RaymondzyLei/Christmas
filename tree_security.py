"""邀请码、恢复码与请求头校验。

设计说明：
- 恢复码使用 32 位去除易混字符（I/O/0/1）的字母表，20 位字符 ≈ 100 bit 熵，
  由 ``secrets`` 生成，登录时使用 ``hmac.compare_digest`` 做常量时间比较。
- 恢复码只在本人登录后的 ``me`` 字段里返回，其他参与者的接口响应永远不会带上它。
"""

from __future__ import annotations

import hmac
import secrets

# 去掉 I O 0 1，避免同学手抄时看错
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"

RECOVERY_GROUPS = 4
RECOVERY_GROUP_LEN = 5


def generate_recovery_code() -> str:
    """生成形如 ``A3KD9-XQF2M-7B8RT-ZW5NQ`` 的个人恢复码。"""
    groups = [
        "".join(secrets.choice(ALPHABET) for _ in range(RECOVERY_GROUP_LEN))
        for _ in range(RECOVERY_GROUPS)
    ]
    return "-".join(groups)


def normalize_recovery(code: str) -> str:
    """把用户手输的恢复码统一成大写并去掉分隔符，方便复制粘贴。"""
    return "".join(ch for ch in code.upper() if ch in ALPHABET)


def verify_recovery(stored: str, provided: str) -> bool:
    """常量时间校验恢复码。"""
    return hmac.compare_digest(normalize_recovery(stored), normalize_recovery(provided))


def secure_equals(left: str, right: str) -> bool:
    """常量时间比较任意字符串（邀请码可能含中文，不能直接用 compare_digest 的 str 版本）。"""
    return hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))
