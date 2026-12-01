"""扇出覆盖券 —— 组广播成功瞬间同票落券；再投与改名单两条写路径先消化券。

口径（拍板锁定，只贯彻「覆盖同票」一臂，不与「假广播缺口」混用）：
- 广播成功须同票落券：券与成员证据、成功宣称同一 BEGIN IMMEDIATE 事务，同成败；
- 覆盖指纹算法折叠名「扇覆六」：组键｜成员号升序竖线拼接回执哈希 → SHA-256 取前六位；
  缺员空串不得冒充已覆盖；广播徽色值等任何非回执原料禁止入料；
- 落券物化只准一条（本模块 落券() 为唯一 INSERT 路径），双写即破；
- 同组再投或改成员名单必须先消化券：无券、券号不符（邻组串填）、回执字节对拍失败
  一律亮错码「扇出覆盖空」，旧回执停在广播成功后水位，广播徽不得残绿；
- 名单改完旧覆盖指纹作废另领；再投与改名单同窗只许一笔（原子消化，对撞腰斩）；
- 半截券（券已落回执未提交）拉起后一律作废，广播徽不得残绿。

错码「扇出覆盖空」专属于本闸口，与进程组杀令的覆盖空错码分家。
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone

__all__ = [
    "名",
    "启用",
    "错误码",
    "算法名",
    "券异常",
    "表名",
    "初始化",
    "清空",
    "算覆盖指纹",
    "落券",
    "取有效券",
    "最近券",
    "取令券",
    "消化券",
    "拉起半截券",
    "广播后再投放行",
    "查现场",
    "巡检包",
    "现场摘要",
]

名 = "扇出覆盖券"
启用 = True
错误码 = "扇出覆盖空"
算法名 = "扇覆六"

券态_有效 = "有效"
券态_已消化 = "已消化"
券态_已作废 = "已作废"
券态_半截 = "半截"

原因_再投 = "广播后再投"
原因_名单改 = "名单改完旧指纹作废另领"
原因_半截拉起 = "半截拉起：券已落回执未提交，作废退回广播成功后水位"


class 券异常(Exception):
    def __init__(self, 码: str, 消息: str, 细节: dict | None = None):
        super().__init__(消息)
        self.码 = 码
        self.消息 = 消息
        self.细节 = 细节 or {}


def _现在() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def 表名() -> str:
    return "扇出覆盖券表"


_建表 = (
    "CREATE TABLE IF NOT EXISTS 扇出覆盖券表 ("
    "编号 INTEGER PRIMARY KEY AUTOINCREMENT, "
    "组键 TEXT NOT NULL DEFAULT '', "
    "覆盖指纹 TEXT NOT NULL DEFAULT '', "
    "券号 TEXT NOT NULL DEFAULT '', "
    "广播令 TEXT NOT NULL DEFAULT '', "
    "状态 TEXT NOT NULL DEFAULT '有效', "
    "时刻 TEXT NOT NULL DEFAULT '', "
    "载荷 TEXT NOT NULL DEFAULT '{}')"
)

_补列 = [
    ("组键", "TEXT NOT NULL DEFAULT ''"),
    ("覆盖指纹", "TEXT NOT NULL DEFAULT ''"),
    ("券号", "TEXT NOT NULL DEFAULT ''"),
    ("广播令", "TEXT NOT NULL DEFAULT ''"),
    ("状态", "TEXT NOT NULL DEFAULT '有效'"),
]


def 初始化(conn) -> None:
    conn.execute(_建表)
    现有 = {r["name"] for r in conn.execute("PRAGMA table_info(扇出覆盖券表)").fetchall()}
    for 列, 定义 in _补列:
        if 列 not in 现有:
            conn.execute(f"ALTER TABLE 扇出覆盖券表 ADD COLUMN {列} {定义}")
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_扇出覆盖券_券号 ON 扇出覆盖券表(券号)"
    )


def 清空(conn) -> None:
    conn.execute("DELETE FROM 扇出覆盖券表")


def _行(r) -> dict | None:
    return dict(r) if r is not None else None


def _载荷(券: dict) -> dict:
    try:
        return json.loads(券.get("载荷") or "{}")
    except (TypeError, json.JSONDecodeError):
        return {}


def 算覆盖指纹(组键: str, 成员回执: list[tuple[str, str]]) -> str:
    """扇覆六：组键｜成员号升序竖线拼接回执哈希 → SHA-256 前六位。

    成员回执 = [(成员号, 回执哈希)]；缺员空串不得冒充已覆盖（当场亮扇出覆盖空）。
    原料只含组键与回执哈希，广播徽色值等展示值禁止入料。
    """
    组键 = (组键 or "").strip()
    if not 组键:
        raise 券异常(错误码, "组键为空，不得算覆盖指纹")
    序 = sorted(((str(m), str(h or "")) for m, h in 成员回执), key=lambda x: x[0])
    if not 序:
        raise 券异常(错误码, "成员回执为空，空串不得冒充已覆盖")
    料 = [组键]
    for 成员号, 哈希 in 序:
        if not 哈希:
            raise 券异常(错误码, f"成员 {成员号} 缺回执哈希，空串不得冒充已覆盖")
        料.append(哈希)
    return _sha("|".join(料))[:6]


def 落券(
    conn,
    组键: str,
    广播令: str,
    波次: int,
    成员回执: list[tuple[str, str]],
    状态: str = 券态_有效,
    时刻: str | None = None,
) -> dict:
    """覆盖券唯一物化路径（物化只准一条，双写即破）。

    须与广播成功宣称同事务调用（同票落券）；回写失败则整票回滚，
    组页不得单独亮广播绿。
    """
    指纹 = 算覆盖指纹(组键, 成员回执)
    券号 = f"cov-{组键}-{int(波次):06d}"
    时刻 = 时刻 or _现在()
    载荷 = {
        "算法": 算法名,
        "广播令": 广播令,
        "成员回执": [[m, h] for m, h in sorted(成员回执, key=lambda x: str(x[0]))],
        "原料": "组键|成员号升序竖线拼接回执哈希",
        "取位": "SHA-256前六位",
    }
    conn.execute(
        "INSERT INTO 扇出覆盖券表(组键,覆盖指纹,券号,广播令,状态,时刻,载荷) "
        "VALUES(?,?,?,?,?,?,?)",
        (组键, 指纹, 券号, 广播令, 状态, 时刻, json.dumps(载荷, ensure_ascii=False)),
    )
    return _行(conn.execute("SELECT * FROM 扇出覆盖券表 WHERE 券号=?", (券号,)).fetchone())


def 取有效券(conn, 组键: str) -> dict | None:
    return _行(
        conn.execute(
            "SELECT * FROM 扇出覆盖券表 WHERE 组键=? AND 状态=? "
            "ORDER BY 编号 DESC LIMIT 1",
            (组键, 券态_有效),
        ).fetchone()
    )


def 最近券(conn, 组键: str) -> dict | None:
    return _行(
        conn.execute(
            "SELECT * FROM 扇出覆盖券表 WHERE 组键=? ORDER BY 编号 DESC LIMIT 1",
            (组键,),
        ).fetchone()
    )


def 取令券(conn, 组键: str, 广播令: str) -> dict | None:
    """绑定某广播令的最新券（成功令的覆盖券，不被后续半截券遮蔽）。"""
    return _行(
        conn.execute(
            "SELECT * FROM 扇出覆盖券表 WHERE 组键=? AND 广播令=? "
            "ORDER BY 编号 DESC LIMIT 1",
            (组键, 广播令),
        ).fetchone()
    )


def 消化券(
    conn,
    组键: str,
    券号: str | None = None,
    终态: str = 券态_已消化,
    原因: str = 原因_再投,
    去向广播令: str = "",
) -> dict:
    """再投/改名单同窗只许一笔：原子把有效券终态化，对撞腰斩亮扇出覆盖空。"""
    券 = 取有效券(conn, 组键)
    if 券 is None:
        raise 券异常(
            错误码,
            f"组 {组键} 无有效覆盖券：揭券后不得改写旧回执并维持广播绿",
            {"组键": 组键},
        )
    if 券号 is not None and 券号 != 券["券号"]:
        raise 券异常(
            错误码,
            f"券号 {券号!r} 与本组有效券 {券['券号']!r} 不符：邻组券号禁串填",
            {"组键": 组键, "券号入参": 券号, "有效券号": 券["券号"]},
        )
    载荷 = _载荷(券)
    载荷.update({"原因": 原因, "处置时": _现在()})
    if 去向广播令:
        载荷["去向广播令"] = 去向广播令
    cur = conn.execute(
        "UPDATE 扇出覆盖券表 SET 状态=?, 载荷=? WHERE 编号=? AND 状态=?",
        (终态, json.dumps(载荷, ensure_ascii=False), 券["编号"], 券态_有效),
    )
    if cur.rowcount != 1:
        raise 券异常(
            错误码,
            f"组 {组键} 覆盖券同窗对撞：再投与改名单只许一笔，本笔腰斩",
            {"组键": 组键, "券号": 券["券号"]},
        )
    券["状态"] = 终态
    券["载荷"] = json.dumps(载荷, ensure_ascii=False)
    return 券


def 拉起半截券(conn) -> list[str]:
    """启动/收尸恢复：半截券（券已落回执未提交）一律作废，广播徽不得残绿。"""
    rows = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM 扇出覆盖券表 WHERE 状态=?", (券态_半截,)
        ).fetchall()
    ]
    拉起 = []
    for 券 in rows:
        载荷 = _载荷(券)
        载荷.update({"原因": 原因_半截拉起, "处置时": _现在()})
        conn.execute(
            "UPDATE 扇出覆盖券表 SET 状态=?, 载荷=? WHERE 编号=? AND 状态=?",
            (券态_已作废, json.dumps(载荷, ensure_ascii=False), 券["编号"], 券态_半截),
        )
        拉起.append(券["券号"])
    return 拉起


def 广播后再投放行(conn, 组键: str = "", 券号: str | None = None) -> bool:
    """再投闸（券层只查不消化）：无有效券或券号不符一律亮扇出覆盖空。"""
    if conn is None or not 组键:
        return True
    券 = 取有效券(conn, 组键)
    if 券 is None:
        raise 券异常(
            错误码,
            f"组 {组键} 无有效覆盖券：揭券后再投拒绝，旧回执停在广播成功后水位",
            {"组键": 组键},
        )
    if 券号 is not None and 券号 != 券["券号"]:
        raise 券异常(
            错误码,
            f"券号 {券号!r} 与本组有效券 {券['券号']!r} 不符：邻组券号禁串填",
            {"组键": 组键, "券号入参": 券号, "有效券号": 券["券号"]},
        )
    return True


def 查现场(conn, 键: str | None = None) -> dict:
    try:
        rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM 扇出覆盖券表 ORDER BY 编号 DESC LIMIT 40"
            ).fetchall()
        ]
    except sqlite3.OperationalError:
        rows = []
    if 键:
        rows = [r for r in rows if 键 in str(r.values())]
    return {
        "证明": rows,
        "闸口": "广播后再投放行",
        "算法": 算法名,
        "错码": 错误码,
        "nn": "20",
        "kind": "fanout-cover",
    }


def 巡检包(payload: dict | None = None) -> dict:
    base = {
        "kind": "fanout-cover",
        "nn": "20",
        "linked": True,
        "enforce": True,
        "算法": 算法名,
        "错码": 错误码,
        "闸口": "广播后再投放行",
    }
    if payload:
        base.update(payload)
    return base


def 现场摘要() -> dict:
    return {
        "nn": "20",
        "mod": 名,
        "table": 表名(),
        "算法": 算法名,
        "错码": 错误码,
    }
