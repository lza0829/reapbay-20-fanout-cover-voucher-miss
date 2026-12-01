"""组信号广播 —— 组级成功灯必须由成员投递证据即时重算，不信自报。

口径：
- 广播瞬间名册 = 提交事务内快照的「运行中且组号命中」进程，按入树时、进程号排序；
- 回执 = 回执链节点 或 位图置位；二者互斥，一次广播只允许一种证据形态；
- 齐集比 = 已回执成员数 / 广播瞬间名册人数；
- 组成功灯 = 宣称成功 ∧ 齐集比==1 ∧ 证据链/位图完整可核 ∧ 无链位双真相。

硬约束：
1. 成员证据与广播宣称同票：同一 BEGIN IMMEDIATE 事务内写齐证据才置「成功」；
2. 成员入组/退组须抢组广播锁，广播窗内一律失败闭；
3. 中途崩溃只留「提交中」意图行，恢复时按广播前廊水位清廊，不留幽灵 gsig- 令；
4. gsig- 令含组号，邻组借令一律拒；
5. 勾选框/客户端自报不算已投，只有链节点或位图置位算证据。
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from app.modules import 扇出覆盖券

__all__ = [
    "名",
    "启用",
    "口径",
    "错误码",
    "广播异常",
    "模拟崩溃",
    "初始化",
    "恢复",
    "事务",
    "入组",
    "退组",
    "广播",
    "校核",
    "消费",
    "状态表",
    "验算表",
    "覆盖核证",
    "演示建三人组",
    "演示清空",
    "锁存在",
]

名 = "组信号广播"
启用 = True
口径 = "组扇出证据（回执链/成员位图互斥）"
错误码 = "FANOUT_HOLE"

回执链 = "回执链"
成员位图 = "成员位图"
_形态集合 = (回执链, 成员位图)
_组号式 = re.compile(r"^[A-Za-z0-9_一-鿿]{1,32}$")


class 广播异常(Exception):
    def __init__(self, 码: str, 消息: str, 细节: dict | None = None):
        super().__init__(消息)
        self.码 = 码
        self.消息 = 消息
        self.细节 = 细节 or {}


class 模拟崩溃(BaseException):
    """模拟进程半截被杀：不触发本进程内的回滚收尾，留给启动恢复。"""


def _现在() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha(s: str | bytes) -> str:
    if isinstance(s, str):
        s = s.encode("utf-8")
    return hashlib.sha256(s).hexdigest()


def _校验组号(组号: str) -> str:
    组号 = (组号 or "").strip()
    if not _组号式.match(组号):
        raise 广播异常(错误码, f"组号非法：{组号!r}（仅字母数字下划线汉字，1-32 位）")
    return 组号


def 初始化(c: sqlite3.Connection) -> None:
    c.execute(
        "CREATE TABLE IF NOT EXISTS 组广播 ("
        "广播令 TEXT PRIMARY KEY, "
        "组号 TEXT NOT NULL, "
        "波次 INTEGER NOT NULL, "
        "信号名 TEXT NOT NULL, "
        "证据形态 TEXT NOT NULL, "
        "名册快照 TEXT NOT NULL DEFAULT '[]', "
        "名册人数 INTEGER NOT NULL DEFAULT 0, "
        "已回执人数 INTEGER NOT NULL DEFAULT 0, "
        "前波链尾 TEXT NOT NULL DEFAULT '', "
        "组级哈希 TEXT NOT NULL DEFAULT '', "
        "链尾哈希 TEXT NOT NULL DEFAULT '', "
        "位图世代 INTEGER, "
        "位图哈希 TEXT NOT NULL DEFAULT '', "
        "状态 TEXT NOT NULL DEFAULT '提交中', "
        "宣称 TEXT NOT NULL DEFAULT '未宣称', "
        "廊前水位 INTEGER NOT NULL DEFAULT 0, "
        "失败形态 TEXT NOT NULL DEFAULT '', "
        "提交时 TEXT NOT NULL, "
        "说明 TEXT NOT NULL DEFAULT '')"
    )
    c.execute(
        "CREATE TABLE IF NOT EXISTS gsig_receipt ("
        "节点号 INTEGER PRIMARY KEY AUTOINCREMENT, "
        "广播令 TEXT NOT NULL, "
        "组号 TEXT NOT NULL, "
        "波次 INTEGER NOT NULL, "
        "成员进程号 TEXT NOT NULL, "
        "序号 INTEGER NOT NULL, "
        "prev_hash TEXT NOT NULL, "
        "node_hash TEXT NOT NULL, "
        "入链时 TEXT NOT NULL, "
        "UNIQUE(广播令, 成员进程号))"
    )
    c.execute(
        "CREATE TABLE IF NOT EXISTS gsig_bitpack ("
        "位包号 INTEGER PRIMARY KEY AUTOINCREMENT, "
        "广播令 TEXT NOT NULL UNIQUE, "
        "组号 TEXT NOT NULL, "
        "波次 INTEGER NOT NULL, "
        "世代 INTEGER NOT NULL, "
        "位图 BLOB NOT NULL, "
        "位图长 INTEGER NOT NULL, "
        "成员序 TEXT NOT NULL, "
        "物化时 TEXT NOT NULL)"
    )
    c.execute(
        "CREATE TABLE IF NOT EXISTS gsig_波次 ("
        "编号 INTEGER PRIMARY KEY, "
        "组号 TEXT NOT NULL, "
        "广播令 TEXT NOT NULL, "
        "出波时 TEXT NOT NULL)"
    )
    c.execute("CREATE TABLE IF NOT EXISTS gsig_计数 (名 TEXT PRIMARY KEY, 值 INTEGER NOT NULL)")
    c.execute("INSERT OR IGNORE INTO gsig_计数(名,值) VALUES('global',0)")
    c.execute(
        "CREATE TABLE IF NOT EXISTS gsig_消费 ("
        "消费号 INTEGER PRIMARY KEY AUTOINCREMENT, "
        "广播令 TEXT NOT NULL, "
        "组号 TEXT NOT NULL, "
        "成员进程号 TEXT NOT NULL, "
        "证据形态 TEXT NOT NULL, "
        "证据摘要 TEXT NOT NULL, "
        "消费时 TEXT NOT NULL, "
        "UNIQUE(广播令, 成员进程号))"
    )
    c.execute(
        "CREATE TABLE IF NOT EXISTS 组广播锁 ("
        "组号 TEXT PRIMARY KEY, "
        "广播令 TEXT NOT NULL, "
        "锁定到 TEXT NOT NULL)"
    )
    扇出覆盖券.初始化(c)


@contextmanager
def 事务(c: sqlite3.Connection):
    
    if getattr(c, "in_transaction", False):
        c.commit()
    c.execute("BEGIN IMMEDIATE")
    try:
        yield
        c.execute("COMMIT")
    except BaseException:
        c.execute("ROLLBACK")
        raise


def _行(r):
    return dict(r) if r is not None else None


def 锁存在(c: sqlite3.Connection, 组号: str) -> dict | None:
    try:
        return _行(c.execute("SELECT * FROM 组广播锁 WHERE 组号=?", (组号,)).fetchone())
    except sqlite3.OperationalError:
        return None


def _锁内断言(c: sqlite3.Connection, 组号: str) -> None:
    锁 = 锁存在(c, 组号)
    if 锁:
        raise 广播异常(
            错误码,
            f"组 {组号} 广播窗锁定（广播令 {锁['广播令']}），成员变更失败闭",
            {"锁": 锁},
        )


def _取最新成功令(c: sqlite3.Connection, 组号: str) -> dict | None:
    return _行(
        c.execute(
            "SELECT * FROM 组广播 WHERE 组号=? AND 状态='成功' AND 宣称='成功' "
            "ORDER BY 波次 DESC LIMIT 1",
            (组号,),
        ).fetchone()
    )


def _券失败(e: 扇出覆盖券.券异常) -> 广播异常:
    return 广播异常(e.码, e.消息, e.细节)


def _改名单核券(c: sqlite3.Connection, 组号: str) -> None:
    """改成员名单入口（与再投入口拆开跑）：组有成功宣称时必须先消化券。

    名单改完旧覆盖指纹作废另领；已作废待另领的新时代允许继续改名单；
    无券（揭券缺口）一律亮扇出覆盖空，失败闭。
    """
    if _取最新成功令(c, 组号) is None:
        return
    if 扇出覆盖券.取有效券(c, 组号) is not None:
        try:
            扇出覆盖券.消化券(
                c, 组号, 终态=扇出覆盖券.券态_已作废, 原因=扇出覆盖券.原因_名单改
            )
        except 扇出覆盖券.券异常 as e:
            raise _券失败(e) from e
        return
    令 = _取最新成功令(c, 组号)
    近 = 扇出覆盖券.取令券(c, 组号, 令["广播令"])
    if 近 and 近["状态"] == 扇出覆盖券.券态_已作废:
        载荷 = json.loads(近["载荷"] or "{}")
        if 载荷.get("原因") == 扇出覆盖券.原因_名单改:
            return
    raise 广播异常(
        扇出覆盖券.错误码,
        f"组 {组号} 改成员名单无有效覆盖券可消化：揭券缺口失败闭",
        {"组号": 组号},
    )


def 入组(c: sqlite3.Connection, 进程号: str, 组号: str) -> dict:
    组号 = _校验组号(组号)
    p = c.execute("SELECT 进程号,态,组号 FROM 进程树 WHERE 进程号=?", (进程号,)).fetchone()
    if p is None:
        raise 广播异常(错误码, f"进程 {进程号} 不在树")
    if p["态"] in ("僵尸", "已收"):
        raise 广播异常(错误码, f"进程 {进程号} 态={p['态']} 不可入组")
    with 事务(c):
        _锁内断言(c, 组号)
        旧 = p["组号"] or ""
        if 旧 != 组号:
            if 旧:
                _改名单核券(c, 旧)
            _改名单核券(c, 组号)
        c.execute("UPDATE 进程树 SET 组号=?, 更新时=? WHERE 进程号=?", (组号, _现在(), 进程号))
    return {"ok": True, "进程号": 进程号, "组号": 组号}


def 退组(c: sqlite3.Connection, 进程号: str) -> dict:
    p = c.execute("SELECT 进程号,态,组号 FROM 进程树 WHERE 进程号=?", (进程号,)).fetchone()
    if p is None:
        raise 广播异常(错误码, f"进程 {进程号} 不在树")
    旧组 = p["组号"] or ""
    with 事务(c):
        if 旧组:
            _锁内断言(c, 旧组)
            _改名单核券(c, 旧组)
        c.execute("UPDATE 进程树 SET 组号='', 更新时=? WHERE 进程号=?", (_现在(), 进程号))
    return {"ok": True, "进程号": 进程号, "原组号": 旧组}


def _名册(c: sqlite3.Connection, 组号: str) -> list[str]:
    return [
        r["进程号"]
        for r in c.execute(
            "SELECT 进程号 FROM 进程树 WHERE 组号=? AND 态='运行' ORDER BY 入树时, 进程号",
            (组号,),
        ).fetchall()
    ]


def _成员回执(c: sqlite3.Connection, 令: dict) -> list[tuple[str, str]]:
    """广播令对应的成员回执哈希（成员号升序由券层再排）；缺员给空串，由扇覆六拒收。"""
    名册 = json.loads(令["名册快照"] or "[]")
    if 令["证据形态"] == 回执链:
        rows = {
            r["成员进程号"]: r["node_hash"]
            for r in c.execute(
                "SELECT 成员进程号, node_hash FROM gsig_receipt WHERE 广播令=?",
                (令["广播令"],),
            ).fetchall()
        }
        return [(m, rows.get(m, "")) for m in 名册]
    位包 = _行(
        c.execute(
            "SELECT 位图 FROM gsig_bitpack WHERE 广播令=?", (令["广播令"],)
        ).fetchone()
    )
    位图哈希 = 令["位图哈希"] or ""
    if 位包 is None or not 位图哈希:
        return [(m, "") for m in 名册]
    位图 = bytes(位包["位图"] or b"")
    out = []
    for i, m in enumerate(名册):
        置位 = i // 8 < len(位图) and bool(位图[i // 8] & (1 << (i % 8)))
        out.append((m, _sha(f"gsig_bitpack|{令['广播令']}|{m}|{i}|{位图哈希}") if 置位 else ""))
    return out


def _再投核券(c: sqlite3.Connection, 组号: str, 券号入参: str | None) -> dict | None:
    """广播成功后再投闸（咬点）：返回待消化的有效券；首播/名单改后的新时代返回 None。

    无券、券号串填（邻组券号塞入参）、成员回执字节对拍失败 → 扇出覆盖空，
    旧回执停在广播成功后水位，不得维持广播绿。
    """
    令 = _取最新成功令(c, 组号)
    if 令 is None:
        return None
    券 = 扇出覆盖券.取有效券(c, 组号)
    if 券 is not None:
        try:
            扇出覆盖券.广播后再投放行(c, 组号, 券号入参)
            实算 = 扇出覆盖券.算覆盖指纹(组号, _成员回执(c, 令))
            if 实算 != 券["覆盖指纹"]:
                raise 扇出覆盖券.券异常(
                    扇出覆盖券.错误码,
                    f"组 {组号} 成员回执字节对拍失败：券指纹 {券['覆盖指纹']} ≠ 实算 {实算}",
                    {"组号": 组号, "券指纹": 券["覆盖指纹"], "实算指纹": 实算},
                )
        except 扇出覆盖券.券异常 as e:
            raise _券失败(e) from e
        return 券
    近 = 扇出覆盖券.取令券(c, 组号, 令["广播令"])
    if 近 and 近["状态"] == 扇出覆盖券.券态_已作废 and 近["广播令"] == 令["广播令"]:
        载荷 = json.loads(近["载荷"] or "{}")
        if 载荷.get("原因") == 扇出覆盖券.原因_名单改:
            if 券号入参:
                raise 广播异常(
                    扇出覆盖券.错误码,
                    f"组 {组号} 旧券已作废另领，券号入参 {券号入参!r} 无的放矢",
                    {"组号": 组号, "券号入参": 券号入参},
                )
            return None
    raise 广播异常(
        扇出覆盖券.错误码,
        f"组 {组号} 揭券后再投：成功宣称无有效覆盖券，不得改旧回执并维持广播绿",
        {"组号": 组号},
    )


def _令号合法(广播令: str, 组号: str) -> bool:
    parts = (广播令 or "").split("-")
    return len(parts) == 3 and parts[0] == "gsig" and parts[1] == 组号 and parts[2].isdigit()


def _取令(c: sqlite3.Connection, 广播令: str) -> dict | None:
    return _行(c.execute("SELECT * FROM 组广播 WHERE 广播令=?", (广播令,)).fetchone())


def _取最新令(c: sqlite3.Connection, 组号: str) -> dict | None:
    return _行(
        c.execute(
            "SELECT * FROM 组广播 WHERE 组号=? ORDER BY 波次 DESC LIMIT 1", (组号,)
        ).fetchone()
    )


def _创世(令: dict) -> str:
    return _sha(
        "gsig-genesis|{}|{}|{}|{}".format(
            令["组号"], 令["广播令"], 令["波次"], 令["前波链尾"] or ""
        )
    )


def 广播(
    c: sqlite3.Connection,
    组号: str,
    信号名: str = "SIGTERM",
    证据形态: str = 回执链,
    券号: str | None = None,
    窗口钩子=None,
    崩溃点: str | None = None,
    崩溃钩子=None,
) -> dict:
    """提交一次组广播（同组再投走同一入口，先过覆盖券闸）。

    两阶段：
    A. 先核覆盖券（再投闸，只查不消化），再落「提交中」意图行 + 组广播锁
       + 广播前信号廊水位（独立提交，供崩溃恢复）；
    B. 在 BEGIN IMMEDIATE 内消化旧券、快照名册、写廊位与证据、同票落新券、
       同票置「成功」，失败整票回滚（券回写失败不得单独亮广播绿）。
    """
    组号 = _校验组号(组号)
    if 证据形态 not in _形态集合:
        raise 广播异常(错误码, f"证据形态非法：{证据形态!r}，只允许 {_形态集合}")

    ts = _现在()
    待消化 = _再投核券(c, 组号, 券号)

    with 事务(c):
        _锁内断言(c, 组号)
        c.execute("UPDATE gsig_计数 SET 值=值+1 WHERE 名='global'")
        波次 = c.execute("SELECT 值 FROM gsig_计数 WHERE 名='global'").fetchone()["值"]
        广播令 = f"gsig-{组号}-{波次:06d}"
        c.execute(
            "INSERT INTO gsig_波次(编号,组号,广播令,出波时) VALUES(?,?,?,?)",
            (波次, 组号, 广播令, ts),
        )
        if c.execute(
            "SELECT 1 FROM 信号廊 WHERE 令号 LIKE ? LIMIT 1", (广播令 + ".%",)
        ).fetchone():
            raise 广播异常(错误码, "信号廊已有本令期权，拒绝复用 gsig- 波次")
        水位 = c.execute("SELECT COALESCE(MAX(rowid),0) n FROM 信号廊").fetchone()["n"]
        前 = c.execute(
            "SELECT 链尾哈希 FROM 组广播 WHERE 组号=? AND 状态='成功' ORDER BY 波次 DESC LIMIT 1",
            (组号,),
        ).fetchone()
        前波链尾 = (前["链尾哈希"] if 前 else "") or ""
        c.execute(
            "INSERT INTO 组广播(广播令,组号,波次,信号名,证据形态,状态,宣称,前波链尾,廊前水位,提交时) "
            "VALUES(?,?,?,?,?,'提交中','未宣称',?,?,?)",
            (广播令, 组号, 波次, 信号名 or "SIGTERM", 证据形态, 前波链尾, 水位, ts),
        )
        c.execute(
            "INSERT INTO 组广播锁(组号,广播令,锁定到) VALUES(?,?,?)",
            (组号, 广播令, ts),
        )

    if 崩溃点 == "落券后":
        # 半截故障注入：券已落、回执未提交（双线程走查用），拉起后必须作废。
        with 事务(c):
            扇出覆盖券.落券(
                c,
                组号,
                广播令,
                波次,
                [(m, "半截占位") for m in _名册(c, 组号)],
                状态=扇出覆盖券.券态_半截,
            )
        if 崩溃钩子 is not None:
            崩溃钩子()
        raise 模拟崩溃(f"模拟崩溃：{广播令} 落券后半截（券已落回执未提交）")

    if 窗口钩子 is not None:
        窗口钩子()
    if 崩溃点 == "前置":
        raise 模拟崩溃(f"模拟崩溃：{广播令} 前置")

    try:
        with 事务(c):
            令 = _取令(c, 广播令)
            if 令 is None or 令["状态"] != "提交中":
                raise 广播异常(错误码, "意图行丢失或已被处理")
            if 待消化 is not None:
                try:
                    扇出覆盖券.消化券(
                        c,
                        组号,
                        券号=待消化["券号"],
                        终态=扇出覆盖券.券态_已消化,
                        原因=扇出覆盖券.原因_再投,
                        去向广播令=广播令,
                    )
                except 扇出覆盖券.券异常 as e:
                    raise _券失败(e) from e
            名册 = _名册(c, 组号)
            if not 名册:
                raise 广播异常(错误码, f"组 {组号} 广播瞬间名册为空，拒绝宣称")
            c.execute(
                "UPDATE 组广播 SET 名册快照=?, 名册人数=? WHERE 广播令=?",
                (json.dumps(名册, ensure_ascii=False), len(名册), 广播令),
            )
            令["名册快照"] = json.dumps(名册, ensure_ascii=False)
            令["名册人数"] = len(名册)

            for m in 名册:
                c.execute(
                    "INSERT INTO 信号廊(令号,目标进程号,信号名,状态,投递时,说明) "
                    "VALUES(?,?,?,'已投递',?,?)",
                    (f"{广播令}.{m}", m, 令["信号名"], ts, f"组广播{证据形态}证据廊位"),
                )
            if 崩溃点 == "写廊中":
                raise 模拟崩溃(f"模拟崩溃：{广播令} 写廊半截")

            组级哈希 = 链尾哈希 = 位图哈希 = ""
            位图世代 = None
            if 证据形态 == 回执链:
                prev = _创世(令)
                for i, m in enumerate(名册):
                    node = _sha(f"{prev}|{广播令}|{组号}|{波次}|{i}|{m}")
                    c.execute(
                        "INSERT INTO gsig_receipt(广播令,组号,波次,成员进程号,序号,prev_hash,node_hash,入链时) "
                        "VALUES(?,?,?,?,?,?,?,?)",
                        (广播令, 组号, 波次, m, i, prev, node, ts),
                    )
                    prev = node
                组级哈希 = 链尾哈希 = prev
            else:
                n = len(名册)
                buf = bytearray((n + 7) // 8)
                for i in range(n):
                    buf[i // 8] |= 1 << (i % 8)
                blob = bytes(buf)
                位图哈希 = _sha(blob)
                位图世代 = 波次
                c.execute(
                    "INSERT INTO gsig_bitpack(广播令,组号,波次,世代,位图,位图长,成员序,物化时) "
                    "VALUES(?,?,?,?,?,?,?,?)",
                    (
                        广播令,
                        组号,
                        波次,
                        位图世代,
                        sqlite3.Binary(blob),
                        len(blob),
                        json.dumps(名册, ensure_ascii=False),
                        ts,
                    ),
                )
            if 崩溃点 == "写证据中":
                raise 模拟崩溃(f"模拟崩溃：{广播令} 写证据半截")

            已回执 = len(名册)
            令["位图哈希"] = 位图哈希
            try:
                扇出覆盖券.落券(c, 组号, 广播令, 波次, _成员回执(c, 令), 时刻=ts)
            except 扇出覆盖券.券异常 as e:
                raise _券失败(e) from e

            c.execute(
                "UPDATE 组广播 SET 已回执人数=?, 前波链尾=?, 组级哈希=?, 链尾哈希=?, "
                "位图世代=?, 位图哈希=?, 状态='成功', 宣称='成功', 失败形态='', 提交时=? "
                "WHERE 广播令=? AND 状态='提交中'",
                (
                    已回执,
                    前波链尾,
                    组级哈希,
                    链尾哈希,
                    位图世代,
                    位图哈希,
                    ts,
                    广播令,
                ),
            )
            if c.execute("SELECT 1 FROM 组广播 WHERE 广播令=? AND 状态='成功' AND 宣称='成功'", (广播令,)).fetchone() is None:
                raise 广播异常(错误码, "宣称更新失败，整票撤回")
            c.execute("DELETE FROM 组广播锁 WHERE 广播令=?", (广播令,))
    except BaseException as e:
        if isinstance(e, 模拟崩溃):

            raise
        _回滚(c, 广播令, 失败形态=_失败名(e), 说明=str(e))
        if isinstance(e, 广播异常):
            raise
        raise 广播异常(错误码, f"广播失败闭：{e}") from e

    return _令摘要(c, _取令(c, 广播令))


def _失败名(e: BaseException) -> str:
    if isinstance(e, 广播异常):
        return "名册为空" if "名册为空" in e.消息 else "提交失败"
    return "提交异常"


def _回滚(c: sqlite3.Connection, 广播令: str, 失败形态: str = "", 说明: str = "") -> None:
    """把一次未完成的广播退回广播前水位：清本令廊位与证据，撤回宣称。"""
    try:
        with 事务(c):
            令 = _取令(c, 广播令)
            if 令 is None:
                return
            水位 = 令["廊前水位"] or 0
            c.execute(
                "DELETE FROM 信号廊 WHERE rowid > ? AND 令号 LIKE ?",
                (水位, 广播令 + ".%"),
            )
            c.execute("DELETE FROM gsig_receipt WHERE 广播令=?", (广播令,))
            c.execute("DELETE FROM gsig_bitpack WHERE 广播令=?", (广播令,))
            c.execute(
                "UPDATE 组广播 SET 状态='已回滚', 宣称='未宣称', 已回执人数=0, "
                "失败形态=?, 说明=? WHERE 广播令=?",
                (失败形态 or 令["失败形态"] or "已回滚", 说明 or 令["说明"], 广播令),
            )
            c.execute("DELETE FROM 组广播锁 WHERE 广播令=?", (广播令,))
    except sqlite3.Error:
        
        pass


def 恢复(c: sqlite3.Connection) -> dict:
    """启动恢复：提交中的半截广播按廊水位清廊、撤宣称、释放锁；半截券拉起作废。"""
    半截 = [
        _行(r)
        for r in c.execute("SELECT * FROM 组广播 WHERE 状态='提交中' ORDER BY 波次").fetchall()
    ]
    已恢复 = []
    for 令 in 半截:
        _回滚(c, 令["广播令"], 失败形态="中途崩溃", 说明="启动恢复：提交中半截广播撤回")
        已恢复.append(令["广播令"])

    幽灵 = [
        r["令号"]
        for r in c.execute(
            "SELECT 令号 FROM 信号廊 WHERE 令号 LIKE 'gsig-%' "
            "AND SUBSTR(令号, 1, INSTR(令号, '.') - 1) NOT IN (SELECT 广播令 FROM 组广播)"
        ).fetchall()
    ]
    if 幽灵:
        with 事务(c):
            for 令号 in 幽灵:
                c.execute("DELETE FROM 信号廊 WHERE 令号=?", (令号,))

    with 事务(c):
        c.execute(
            "DELETE FROM 组广播锁 WHERE 广播令 NOT IN "
            "(SELECT 广播令 FROM 组广播 WHERE 状态='提交中')"
        )
        拉起券 = 扇出覆盖券.拉起半截券(c)
    return {"ok": True, "已恢复": 已恢复, "幽灵令": 幽灵, "拉起半截券": 拉起券}


def _核令(c: sqlite3.Connection, 令: dict) -> dict:
    """按证据即时重算一次广播：不信任 组广播.宣称/已回执人数 的自报值。"""
    组号 = 令["组号"]
    广播令 = 令["广播令"]
    名册 = json.loads(令["名册快照"] or "[]")
    n = len(名册)
    已回执 = 0
    空洞: list[str] = []
    失败形态 = ""
    证据完整 = True
    链尾实算 = ""
    位图实算 = ""
    证据灯 = "灭"
    valid = False

    if 令["状态"] != "成功" or 令["宣称"] != "成功":
        失败形态 = 令["失败形态"] or "未宣称成功"
        空洞 = list(名册)
    elif 令["证据形态"] == 回执链:
        nodes = [
            _行(r)
            for r in c.execute(
                "SELECT * FROM gsig_receipt WHERE 广播令=? ORDER BY 序号", (广播令,)
            ).fetchall()
        ]
        双真相 = c.execute(
            "SELECT 1 FROM gsig_bitpack WHERE 广播令=? LIMIT 1", (广播令,)
        ).fetchone()
        by_member: dict[str, list[dict]] = {}
        for nd in nodes:
            by_member.setdefault(nd["成员进程号"], []).append(nd)
        prev = _创世(令)
        缺位: list[int] = []
        for i, m in enumerate(名册):
            ns = by_member.get(m) or []
            if len(ns) != 1:
                缺位.append(i)
                continue
            nd = ns[0]
            if nd["序号"] != i:
                缺位.append(i)
                证据完整 = False
                失败形态 = 失败形态 or "序号断裂"
                prev = nd["node_hash"]
                continue
            if nd["prev_hash"] != prev:
                缺位.append(i)
                证据完整 = False
                失败形态 = 失败形态 or "链断"
                prev = nd["node_hash"]
                continue
            prev = nd["node_hash"]
        链尾实算 = prev
        幽灵节点 = [m for m in by_member if m not in 名册]
        if 幽灵节点:
            证据完整 = False
            失败形态 = 失败形态 or "幽灵节点"
        if len(nodes) != n:
            证据完整 = False
        if prev != (令["链尾哈希"] or ""):
            证据完整 = False
        if 缺位:
            if 缺位 == list(range(缺位[0], n)) and 缺位[0] > 0:
                失败形态 = "链尾缺失"
            elif len(缺位) == n:
                失败形态 = "证据全缺"
            else:
                失败形态 = 失败形态 or "缺回执节点"
        elif not 证据完整 and not 失败形态:
            失败形态 = "链尾不一致"
        if 双真相:
            证据完整 = False
            失败形态 = "链位双真相"
        已回执 = n - len(缺位)
        空洞 = [名册[i] for i in 缺位]
    elif 令["证据形态"] == 成员位图:
        位包 = _行(
            c.execute("SELECT * FROM gsig_bitpack WHERE 广播令=?", (广播令,)).fetchone()
        )
        双真相 = c.execute(
            "SELECT 1 FROM gsig_receipt WHERE 广播令=? LIMIT 1", (广播令,)
        ).fetchone()
        if 双真相:
            证据完整 = False
            失败形态 = "链位双真相"
        if 位包 is None:
            证据完整 = False
            失败形态 = 失败形态 or "位图缺失"
            空洞 = list(名册)
        else:
            位图 = bytes(位包["位图"] or b"")
            位图实算 = _sha(位图)
            成员序 = json.loads(位包["成员序"] or "[]")
            if 位包["组号"] != 组号 or 位包["波次"] != 令["波次"]:
                证据完整 = False
                失败形态 = 失败形态 or "位图世代不符"
            if 位包["世代"] != 令["位图世代"]:
                证据完整 = False
                失败形态 = 失败形态 or "位图世代不符"
            if 成员序 != 名册:
                证据完整 = False
                失败形态 = 失败形态 or "位图名册不符"
            for i, m in enumerate(名册):
                if i // 8 >= len(位图) or not (位图[i // 8] & (1 << (i % 8))):
                    空洞.append(m)
            已回执 = n - len(空洞)
            if 已回执 != n:
                证据完整 = False
                if not 失败形态:
                    失败形态 = "位图缺位"
            if 位图实算 != (令["位图哈希"] or ""):
                证据完整 = False
                失败形态 = 失败形态 or "位图哈希不符"
    else:
        证据完整 = False
        失败形态 = "证据形态非法"

    if n == 0:
        证据完整 = False
        失败形态 = 失败形态 or "名册为空"
    齐集比 = (已回执 / n) if n else 0.0
    valid = bool(
        令["状态"] == "成功"
        and 令["宣称"] == "成功"
        and n > 0
        and 已回执 == n
        and 证据完整
    )
    证据灯 = "亮" if valid else "灭"

    券 = 扇出覆盖券.取有效券(c, 组号)
    近 = 券 or 扇出覆盖券.最近券(c, 组号)
    实算指纹 = ""
    if 令["状态"] == "成功" and 令["宣称"] == "成功":
        try:
            实算指纹 = 扇出覆盖券.算覆盖指纹(组号, _成员回执(c, 令))
        except 扇出覆盖券.券异常:
            实算指纹 = ""
    对拍 = bool(券 and 实算指纹 and 券["覆盖指纹"] == 实算指纹)
    广播徽 = bool(valid and 对拍)
    if 券 is None:
        核对戳 = f"{扇出覆盖券.算法名}#无券"
    else:
        核对戳 = (
            f"{扇出覆盖券.算法名}#{券['覆盖指纹']}|{实算指纹 or '∅'}|"
            f"{'对得上' if 对拍 else '对不上'}"
        )
    return {
        "组号": 组号,
        "广播令": 广播令,
        "波次": 令["波次"],
        "信号名": 令["信号名"],
        "证据形态": 令["证据形态"],
        "状态": 令["状态"],
        "宣称": 令["宣称"],
        "名册人数": n,
        "已回执人数": 已回执,
        "齐集比": 齐集比,
        "证据灯": 证据灯,
        "valid": valid,
        "空洞名单": 空洞,
        "失败形态": 失败形态,
        "错误码": (错误码 if not valid and 令["宣称"] == "成功" else ("FANOUT_NO_CLAIM" if not valid else "")),
        "链尾哈希": 链尾实算 or (令["链尾哈希"] or ""),
        "位图哈希": 位图实算 or (令["位图哈希"] or ""),
        "前波链尾": 令["前波链尾"] or "",
        "名册": 名册,
        "算法": 扇出覆盖券.算法名,
        "券有无": 券 is not None,
        "券态": (近["状态"] if 近 else "无券"),
        "券号": (近["券号"] if 近 else ""),
        "覆盖指纹": (近["覆盖指纹"] if 近 else ""),
        "实算指纹": 实算指纹,
        "核对戳": 核对戳,
        "广播徽": 广播徽,
    }


def 校核(c: sqlite3.Connection, 组号: str) -> dict:
    组号 = _校验组号(组号)
    令 = _取最新令(c, 组号)
    if 令 is None:
        return {
            "组号": 组号,
            "广播令": None,
            "波次": 0,
            "证据形态": None,
            "名册人数": 0,
            "已回执人数": 0,
            "齐集比": 0.0,
            "证据灯": "灭",
            "valid": False,
            "宣称": "未宣称",
            "空洞名单": [],
            "失败形态": "无广播",
            "错误码": 错误码,
            "链尾哈希": "",
            "位图哈希": "",
            "前波链尾": "",
            "名册": [],
            "算法": 扇出覆盖券.算法名,
            "券有无": False,
            "券态": "无券",
            "券号": "",
            "覆盖指纹": "",
            "实算指纹": "",
            "核对戳": f"{扇出覆盖券.算法名}#无广播",
            "广播徽": False,
        }
    return _核令(c, 令)


def 消费(c: sqlite3.Connection, 组号: str, 广播令: str, 成员进程号: str) -> dict:
    组号 = _校验组号(组号)
    if not _令号合法(广播令, 组号):
        raise 广播异常(错误码, f"邻组禁借 gsig- 令：{广播令!r} 不属于组 {组号!r}")
    ts = _现在()
    with 事务(c):
        令 = _取令(c, 广播令)
        if 令 is None or 令["组号"] != 组号:
            raise 广播异常(错误码, f"广播令 {广播令} 不存在或不属于组 {组号}")
        核 = _核令(c, 令)
        if not 核["valid"]:
            raise 广播异常(
                错误码,
                f"广播证据不完整（{核['失败形态'] or '未宣称'}），消费拒绝",
                {"核证": 核},
            )
        名册 = 核["名册"]
        if 成员进程号 not in 名册:
            raise 广播异常(错误码, f"{成员进程号} 不在本波广播瞬间名册，禁止吃本波回执")
        p = c.execute("SELECT 态,组号 FROM 进程树 WHERE 进程号=?", (成员进程号,)).fetchone()
        if p is None or p["态"] != "运行":
            raise 广播异常(错误码, f"{成员进程号} 当前不可消费（态={p['态'] if p else '缺失'}）")
        if (p["组号"] or "") != 组号:
            raise 广播异常(
                错误码,
                f"{成员进程号} 已退出组 {组号}，不准再吃本波回执",
            )
        已消费 = c.execute(
            "SELECT 1 FROM gsig_消费 WHERE 广播令=? AND 成员进程号=?",
            (广播令, 成员进程号),
        ).fetchone()
        if 已消费:
            raise 广播异常(错误码, f"{成员进程号} 已消费过本波回执，禁止重复消费")
        if 令["证据形态"] == 回执链:
            nd = c.execute(
                "SELECT node_hash FROM gsig_receipt WHERE 广播令=? AND 成员进程号=?",
                (广播令, 成员进程号),
            ).fetchone()
            if nd is None:
                raise 广播异常(错误码, f"{成员进程号} 回执链无节点，消费拒绝")
            摘要 = nd["node_hash"]
        elif 令["证据形态"] == 成员位图:
            位包 = c.execute(
                "SELECT 位图, 成员序, 世代 FROM gsig_bitpack WHERE 广播令=?", (广播令,)
            ).fetchone()
            if 位包 is None:
                raise 广播异常(错误码, "位图行缺失，消费拒绝")
            位图 = bytes(位包["位图"] or b"")
            idx = 名册.index(成员进程号)
            if idx // 8 >= len(位图) or not (位图[idx // 8] & (1 << (idx % 8))):
                raise 广播异常(错误码, f"{成员进程号} 位图未置位，消费拒绝")
            摘要 = f"gsig_bitpack:世代{位包['世代']}:bit{idx}"
        else:
            raise 广播异常(错误码, "证据形态非法，消费拒绝")
        c.execute(
            "INSERT INTO gsig_消费(广播令,组号,成员进程号,证据形态,证据摘要,消费时) VALUES(?,?,?,?,?,?)",
            (广播令, 组号, 成员进程号, 令["证据形态"], 摘要, ts),
        )
        c.execute(
            "UPDATE 信号廊 SET 状态='已消费' WHERE 令号=?",
            (f"{广播令}.{成员进程号}",),
        )
    return {
        "ok": True,
        "组号": 组号,
        "广播令": 广播令,
        "成员进程号": 成员进程号,
        "证据形态": 令["证据形态"],
        "证据摘要": 摘要,
        "齐集比": 核["齐集比"],
    }


def _令摘要(c: sqlite3.Connection, 令: dict | None) -> dict | None:
    if 令 is None:
        return None
    核 = _核令(c, 令)
    return {
        "广播令": 令["广播令"],
        "组号": 令["组号"],
        "波次": 令["波次"],
        "证据形态": 令["证据形态"],
        "状态": 令["状态"],
        "宣称": 令["宣称"],
        "名册人数": 令["名册人数"],
        "已回执人数": 令["已回执人数"],
        "齐集比": 核["齐集比"],
        "证据灯": 核["证据灯"],
        "valid": 核["valid"],
        "链尾哈希": 核["链尾哈希"],
        "位图哈希": 核["位图哈希"],
        "空洞名单": 核["空洞名单"],
        "失败形态": 核["失败形态"],
    }


def 状态表(c: sqlite3.Connection) -> list[dict]:
    rows = c.execute("SELECT * FROM 组广播 ORDER BY 波次").fetchall()
    return [_令摘要(c, _行(r)) for r in rows]


def 验算表(c: sqlite3.Connection) -> list[dict]:
    组们 = [
        r["组号"]
        for r in c.execute("SELECT DISTINCT 组号 FROM 组广播 ORDER BY 组号").fetchall()
    ]
    out = []
    for 组号 in 组们:
        核 = 校核(c, 组号)
        差 = 核["名册人数"] - 核["已回执人数"]
        out.append(
            {
                "组号": 组号,
                "广播令": 核["广播令"],
                "名册人数": 核["名册人数"],
                "已回执人数": 核["已回执人数"],
                "齐集差": 差,
                "齐集比": 核["齐集比"],
                "空洞名单": 核["空洞名单"],
                "证据形态": 核["证据形态"],
                "证据灯": 核["证据灯"],
                "valid": 核["valid"],
                "失败形态": 核["失败形态"],
                "券态": 核["券态"],
                "券有无": 核["券有无"],
                "覆盖指纹": 核["覆盖指纹"],
                "广播徽": 核["广播徽"],
            }
        )
    return out


def 覆盖核证(c: sqlite3.Connection, 组号: str) -> dict:
    """只读口：交回组键、覆盖指纹、券有无、广播徽、核对戳（徽色与券态分列）。"""
    核 = 校核(c, 组号)
    return {
        "组键": 组号,
        "算法": 核["算法"],
        "覆盖指纹": 核["覆盖指纹"],
        "实算指纹": 核["实算指纹"],
        "券有无": 核["券有无"],
        "券态": 核["券态"],
        "券号": 核["券号"],
        "广播徽": 核["广播徽"],
        "核对戳": 核["核对戳"],
        "广播令": 核["广播令"],
        "宣称": 核["宣称"],
        "证据灯": 核["证据灯"],
        "valid": 核["valid"],
    }


def 演示建三人组(c: sqlite3.Connection, 组号: str = "ops") -> dict:
    """预置 pA/pB/pC 到组；已存在则改挂组号（不重复建进程）。"""
    组号 = _校验组号(组号)
    from app.modules import 进程信号收尸

    成员 = [("pA", "成员甲"), ("pB", "成员乙"), ("pC", "成员丙")]
    已建 = []
    for pid, 名 in 成员:
        p = c.execute("SELECT 1 FROM 进程树 WHERE 进程号=?", (pid,)).fetchone()
        if p:
            入组(c, pid, 组号)
        else:
            进程信号收尸.登记进程(c, pid, 名, "1", 组号)
        已建.append(pid)
    return {"ok": True, "组号": 组号, "成员": 已建}


def 演示清空(c: sqlite3.Connection) -> dict:
    """清演示证据与覆盖券，保留 gsig_波次/计数（波次只增不改）。"""
    with 事务(c):
        for t in ("gsig_消费", "gsig_receipt", "gsig_bitpack", "组广播", "组广播锁"):
            c.execute(f"DELETE FROM {t}")
        扇出覆盖券.清空(c)
    return {"ok": True}

