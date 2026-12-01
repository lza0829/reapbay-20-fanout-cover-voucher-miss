
"""assert_fanout_no_hole.py —— 组信号广播底线验收。

不变量：
  I1 组成功灯不空亮：宣称成功 ⟹ 齐集比==1 ∧ 名册每人有可核证据 ∧ 无空洞；
  I2 缺链尾 ⟹ 组成功灯灭，失败形态=「链尾缺失」；
  I3 缺位图 ⟹ 消费拒绝，失败形态=「位图缺失」；
  I4 两种失败形态必须可区分；
  I5 邻组禁借 gsig- 令；
  I6 广播窗内成员入/退组抢锁必失败闭；
  I7 半截杀后廊无幽灵令，恢复后组灯不空亮；
  I8 gsig- 波次只增不改；组表自报值不得掩盖证据空洞（篡改自报仍报洞）。

退出码 0 = 全部成立；1 = 有不变量被打破。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import tempfile
import traceback
import urllib.error
import urllib.request

失败 = []
_根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
夹具根 = os.path.join(_根, "fixtures", "02-group-signal-fanout")


def _载夹具(相对路径: str):
    """按路径加载夹具模块；不把夹具目录塞进 sys.path，避免被夹具里的同名文件劫持 import。"""
    路径 = os.path.join(夹具根, 相对路径)
    spec = importlib.util.spec_from_file_location("夹具_" + os.path.splitext(os.path.basename(路径))[0], 路径)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def 断(条件: bool, 名: str, 详情: str = "") -> bool:
    if 条件:
        print(f"  PASS  {名}")
        return True
    print(f"  FAIL  {名}  {详情}")
    失败.append(f"{名} {详情}".strip())
    return False





def 进程内跑() -> None:
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))
    os.environ["数据目录"] = tempfile.mkdtemp(prefix="fanout-assert-")
    from app import seed
    from app.db import 连接
    from app.modules import 进程信号收尸, 组信号广播 as G

    seed.初始化库()
    c = 连接()
    进程信号收尸.演示复位(c)
    G.演示清空(c)
    G.演示建三人组(c, "ops")

    print("I1 组成功灯不空亮（回执链臂）")
    令1 = G.广播(c, "ops", "SIGTERM", G.回执链)
    核1 = G.校核(c, "ops")
    断(令1["宣称"] == "成功" and 核1["valid"] and 核1["齐集比"] == 1.0 and not 核1["空洞名单"],
       "宣称成功且齐集比=1、无空洞", json.dumps(核1, ensure_ascii=False))
    断(核1["证据形态"] == G.回执链 and len(核1["名册"]) == 3, "回执链臂三人名册")

    链夹 = _载夹具(os.path.join("hash_receipt_spine", "期望链.py"))
    期望 = 链夹.期望节点(名册=核1["名册"], 波次=令1["波次"], 广播令=令1["广播令"])
    实节点 = [
        dict(r)
        for r in c.execute(
            "SELECT 序号,成员进程号,prev_hash,node_hash FROM gsig_receipt WHERE 广播令=? ORDER BY 序号",
            (令1["广播令"],),
        ).fetchall()
    ]
    断(实节点 == 期望["节点"], "落库链节点与 hash_receipt_spine 夹具逐字节一致")
    断(核1["链尾哈希"] == 期望["链尾哈希"], "链尾哈希 = 组级滚动哈希")

    print("I2 抹掉链尾 → 组成功灯灭（失败形态=链尾缺失）")
    c.execute("DELETE FROM gsig_receipt WHERE 广播令=? AND 成员进程号='pC'", (令1["广播令"],))
    c.commit()
    核2 = G.校核(c, "ops")
    断(核2["宣称"] == "成功" and not 核2["valid"] and 核2["证据灯"] == "灭", "缺链尾后灯灭但宣称仍在")
    断(核2["失败形态"] == "链尾缺失", "失败形态=链尾缺失", 核2["失败形态"])
    断(核2["空洞名单"] == ["pC"], "漏投名单只剩 pC", str(核2["空洞名单"]))
    链尾失败形态 = 核2["失败形态"]

    print("I2b 篡改组表自报仍按证据报洞")
    c.execute("UPDATE 组广播 SET 已回执人数=3 WHERE 广播令=?", (令1["广播令"],))
    c.commit()
    核2b = G.校核(c, "ops")
    断(not 核2b["valid"] and 核2b["已回执人数"] == 2, "自报回执数被证据覆盖", str(核2b["已回执人数"]))

    print("I3 位图臂：抹掉位包行 → 消费拒绝（失败形态=位图缺失）")
    G.演示清空(c)
    令3 = G.广播(c, "ops", "SIGTERM", G.成员位图)
    核3 = G.校核(c, "ops")
    断(令3["宣称"] == "成功" and 核3["valid"] and 核3["证据形态"] == G.成员位图, "位图臂齐集")
    位夹 = _载夹具(os.path.join("member_bitpack", "期望位包.py"))
    位包 = c.execute("SELECT 位图,成员序,世代,组号,波次 FROM gsig_bitpack WHERE 广播令=?", (令3["广播令"],)).fetchone()
    断(bytes(位包["位图"]) == 位夹.期望位图(名册=核3["名册"]), "位包 BLOB 与 member_bitpack 夹具逐字节一致")
    断(位包["组号"] == "ops" and 位包["波次"] == 令3["波次"] and 位包["世代"] == 令3["波次"],
       "位包行含组号/波次/世代")
    try:
        G.消费(c, "ops", 令3["广播令"], "pA")
        断(True, "位图完整时消费成功")
    except G.广播异常 as e:
        断(False, "首次消费不应失败", e.消息)
    c.execute("DELETE FROM gsig_bitpack WHERE 广播令=?", (令3["广播令"],))
    c.commit()
    核3b = G.校核(c, "ops")
    断(核3b["失败形态"] == "位图缺失" and not 核3b["valid"], "失败形态=位图缺失", 核3b["失败形态"])
    try:
        G.消费(c, "ops", 令3["广播令"], "pA")
        断(False, "缺位包时消费应被拒")
    except G.广播异常 as e:
        断(True, "缺位包时消费拒绝")
    位图失败形态 = 核3b["失败形态"]

    print("I3b 位图缺位（清第 1 位）→ 灯灭且空洞可列")
    G.演示清空(c)
    令3c = G.广播(c, "ops", "SIGTERM", G.成员位图)
    row = c.execute("SELECT 位图 FROM gsig_bitpack WHERE 广播令=?", (令3c["广播令"],)).fetchone()
    blob = bytearray(bytes(row["位图"]))
    blob[0] &= 0xFD  
    c.execute("UPDATE gsig_bitpack SET 位图=? WHERE 广播令=?", (blob, 令3c["广播令"]))
    c.commit()
    核3c = G.校核(c, "ops")
    断(not 核3c["valid"] and 核3c["空洞名单"] == ["pB"], "位图缺位→空洞 pB", str(核3c["空洞名单"]))

    print("I4 两种失败形态可区分")
    断(链尾失败形态 != 位图失败形态, "链尾缺失 ≠ 位图缺失", f"{链尾失败形态} vs {位图失败形态}")

    print("I5 邻组禁借 gsig- 令")
    断(not G._令号合法("gsig-other-000009", "ops"), "邻组令号非法")
    try:
        G.消费(c, "ops", "gsig-other-000009", "pA")
        断(False, "邻组令应被拒")
    except G.广播异常 as e:
        断(e.码 == G.错误码, "邻组令拒绝且码=FANOUT_HOLE")

    print("I6 广播窗内入/退组失败闭")
    G.演示清空(c)
    窗内 = {}

    def 钩子():
        try:
            G.退组(c, "pB")
            窗内["退"] = "未失败"
        except G.广播异常 as e:
            c.rollback() if c.in_transaction else None
            窗内["退"] = e.码
        try:
            G.入组(c, "pC", "ops")
            窗内["入"] = "未失败"
        except G.广播异常 as e:
            c.rollback() if c.in_transaction else None
            窗内["入"] = e.码

    令6 = G.广播(c, "ops", "SIGTERM", G.回执链, 窗口钩子=钩子)
    断(窗内.get("退") == G.错误码 and 窗内.get("入") == G.错误码, "窗内入/退均失败闭", str(窗内))
    断(令6["宣称"] == "成功" and G.校核(c, "ops")["valid"], "窗内抢锁不影响本票")

    print("I7 半截杀 → 恢复后无幽灵令、灯不空亮")
    G.演示清空(c)
    try:
        G.广播(c, "ops", "SIGTERM", G.回执链, 崩溃点="写证据中")
        断(False, "应触发模拟崩溃")
    except G.模拟崩溃:
        断(True, "模拟崩溃已触发")
    半截 = c.execute("SELECT 状态 FROM 组广播 ORDER BY 波次 DESC LIMIT 1").fetchone()
    断(半截 and 半截["状态"] == "提交中", "崩溃后留提交中意图行")
    恢复 = G.恢复(c)
    核7 = G.校核(c, "ops")
    幽灵 = c.execute(
        "SELECT COUNT(*) n FROM 信号廊 WHERE 令号 LIKE 'gsig-%.%' "
        "AND SUBSTR(令号,1,INSTR(令号,'.')-1) NOT IN (SELECT 广播令 FROM 组广播 WHERE 状态='成功')"
    ).fetchone()["n"]
    断(幽灵 == 0, "恢复后无幽灵 gsig- 廊令", str(恢复))
    断(核7["证据灯"] == "灭" and not 核7["valid"], "恢复后组灯灭", str(核7))

    print("I8 gsig- 波次只增不改 + 链尾/波次同屏")
    波次们 = [r["编号"] for r in c.execute("SELECT 编号 FROM gsig_波次 ORDER BY 编号").fetchall()]
    断(波次们 == sorted(set(波次们)), "波次严格递增且不重复", str(波次们))
    令8 = G.广播(c, "ops", "SIGTERM", G.回执链)
    核8 = G.校核(c, "ops")
    成功令 = c.execute(
        "SELECT 广播令,波次,链尾哈希 FROM 组广播 WHERE 广播令=?", (令8["广播令"],)
    ).fetchone()
    断(bool(核8["链尾哈希"]) and 成功令 is not None and 成功令["链尾哈希"] == 核8["链尾哈希"],
       "成功波次带链尾哈希同屏", str(dict(成功令) if 成功令 else None))

    print("I9 成功宣称与成员空洞不得长期并存（端到端不变量）")
    坏 = []
    for r in c.execute("SELECT * FROM 组广播 WHERE 宣称='成功'").fetchall():
        核 = G._核令(c, dict(r))
        if not 核["valid"]:
            坏.append((r["广播令"], 核["失败形态"]))
    断(not 坏, "所有宣称成功票均证据齐集", str(坏))

    print("I10 覆盖券：同票落券·揭券后再投亮扇出覆盖空·旧回执停广播成功后水位")
    from app.modules import 扇出覆盖券 as V

    G.演示清空(c)
    令A = G.广播(c, "ops", "SIGTERM", G.回执链)
    券A = V.取有效券(c, "ops")
    断(券A is not None and len(券A["覆盖指纹"]) == 6, "广播成功同票落券（扇覆六前六位）",
       str(券A))
    断(券A["券号"].startswith("cov-ops-"), "券号含组键", 券A["券号"])
    核A = G.校核(c, "ops")
    断(核A["广播徽"] and 核A["券有无"] and "对得上" in 核A["核对戳"], "徽绿须券有效且对拍得上",
       核A["核对戳"])
    旧回执 = [
        dict(r)
        for r in c.execute(
            "SELECT 成员进程号,序号,prev_hash,node_hash FROM gsig_receipt WHERE 广播令=? ORDER BY 序号",
            (令A["广播令"],),
        ).fetchall()
    ]
    令B = G.广播(c, "ops", "SIGTERM", G.回执链, 券号=券A["券号"])
    断(令B["宣称"] == "成功" and V.取有效券(c, "ops")["券号"] != 券A["券号"],
       "广播后再投：旧券消化新券另领")
    断([
        dict(r)
        for r in c.execute(
            "SELECT 成员进程号,序号,prev_hash,node_hash FROM gsig_receipt WHERE 广播令=? ORDER BY 序号",
            (令A["广播令"],),
        ).fetchall()
    ] == 旧回执, "再投后旧回执字节不动")
    c.execute("DELETE FROM 扇出覆盖券表 WHERE 组键='ops'")
    c.commit()
    旧回执B = [
        dict(r)
        for r in c.execute(
            "SELECT 成员进程号,序号,prev_hash,node_hash FROM gsig_receipt WHERE 广播令=? ORDER BY 序号",
            (令B["广播令"],),
        ).fetchall()
    ]
    try:
        G.广播(c, "ops", "SIGTERM", G.回执链)
        断(False, "揭券后再投应被拒")
    except G.广播异常 as e:
        断(e.码 == "扇出覆盖空", "揭券后再投亮扇出覆盖空", e.码)
    断([
        dict(r)
        for r in c.execute(
            "SELECT 成员进程号,序号,prev_hash,node_hash FROM gsig_receipt WHERE 广播令=? ORDER BY 序号",
            (令B["广播令"],),
        ).fetchall()
    ] == 旧回执B, "揭券再投被拒后旧回执字节不动")
    断(not G.校核(c, "ops")["广播徽"], "无券不得维持广播绿")

    c.close()





def http(method: str, path: str, body: dict | None = None):
    url = BASE.rstrip("/") + path
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            raw = r.read().decode()
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            return e.code, json.loads(raw)
        except json.JSONDecodeError:
            return e.code, raw
    try:
        return 200, json.loads(raw)
    except json.JSONDecodeError:
        return 200, raw


def http跑() -> None:
    st, _ = http("POST", "/fanout/demo/reset", {"组号": "ops"})
    断(st == 200, "复位演示证据")
    st, r = http("POST", "/fanout/demo/three_member", {"组号": "ops"})
    断(st == 200 and r.get("成员") == ["pA", "pB", "pC"], "three_member 建组 pA/pB/pC", str(r))
    st, r = http("POST", "/fanout/broadcast", {"组号": "ops", "信号名": "SIGTERM", "证据形态": "回执链"})
    断(st == 200 and r.get("宣称") == "成功", "回执链臂广播成功", str(r))
    令 = r.get("广播令")
    st, 核 = http("GET", "/fanout/check/ops")
    断(st == 200 and 核["valid"] and 核["齐集比"] == 1.0, "核证 GET /fanout/check 齐集=1", str(核))
    断(all(k in 核 for k in ("组号", "广播令", "齐集比", "证据形态", "valid")), "核证字段齐全")
    st, r = http("POST", "/fanout/consume", {"组号": "ops", "广播令": 令, "成员进程号": "pA"})
    断(st == 200, "完整链消费成功", str(r))
    st, r = http("POST", "/fanout/consume", {"组号": "ops", "广播令": 令, "成员进程号": "pB"})
    断(st == 200, "pB 亦可消费（仍在组）", str(r))
    st, r = http("POST", "/fanout/consume", {"组号": "other", "广播令": 令, "成员进程号": "pA"})
    断(st == 409, "邻组借令被拒", str(r))

    st, r = http("POST", "/fanout/demo/leave_midway", {"组号": "ops", "证据形态": "回执链"})
    断(st == 200, "中途退组演示完成", str(r))
    断(r["踢出"]["ok"] is False, "窗内退组失败闭", str(r.get("踢出")))
    断(r["广播"]["宣称"] == "成功", "广播仍宣称成功")
    断(r["pB消费"]["ok"] is False, "被踢 pB 不准吃本波回执", str(r.get("pB消费")))

    st, r = http("POST", "/fanout/_crash", {"组号": "ops", "证据形态": "成员位图", "崩溃点": "写证据中"})
    断(st == 200 and not r["校核"]["valid"], "半截崩溃恢复后灯灭", str(r))
    st, w = http("GET", "/fanout/waves")
    断(st == 200 and "状态表" in w and "验算表" in w, "波次/验算表可读")
    断(all(isinstance(x.get("齐集差"), int) for x in w["验算表"]), "收尸验算齐集差为整数")


def 主():
    global BASE
    p = argparse.ArgumentParser()
    p.add_argument("--base", default="", help="如 http://127.0.0.1:12300；缺省走进程内库")
    a = p.parse_args()
    try:
        if a.base:
            BASE = a.base
            http跑()
        else:
            进程内跑()
    except Exception:
        traceback.print_exc()
        失败.append("未捕获异常")
    print()
    if 失败:
        print(f"结论：{len(失败)} 项不成立")
        for x in 失败:
            print("  -", x)
        return 1
    print("结论：组广播无空洞 —— 全部不变量成立")
    return 0


if __name__ == "__main__":
    sys.exit(主())
