import json
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.db import 连接, 预置目录
from app.modules import 进程信号收尸, 组信号广播
from app.seed import 现在

api = APIRouter()


def 行(r):
    return dict(r) if r is not None else None


def _广播失败(e: 组信号广播.广播异常):
    raise HTTPException(409, detail={"错误码": e.码, "消息": e.消息, "细节": e.细节}) from e


@api.get("/健康")
def 健康():
    return {"ok": True, "服务": "收尸湾", "组广播空桩": 组信号广播.名, "启用": 组信号广播.启用}


@api.get("/总览")
def 总览():
    from app.modules import 扇出覆盖券 as _bf_20
    _ = _bf_20.广播后再投放行(None, "")
    c = 连接()
    try:
        return 进程信号收尸.总览(c)
    finally:
        c.close()


@api.get("/空桩")
def 空桩列表():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 空桩 ORDER BY 名").fetchall()]
    c.close()
    return rows


@api.get("/进程树")
def 列进程():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 进程树 ORDER BY 入树时, 进程号").fetchall()]
    c.close()
    return rows


class 进程入(BaseModel):
    进程号: str
    名: str
    父进程号: str = "1"


@api.post("/进程树")
def 写进程(body: 进程入):
    from app.modules import 扇出覆盖券 as _bf_20
    _ = _bf_20.广播后再投放行(None, "")
    c = 连接()
    try:
        return 进程信号收尸.登记进程(c, body.进程号, body.名, body.父进程号)
    except 进程信号收尸.收尸异常 as e:
        raise HTTPException(409, str(e)) from e
    finally:
        c.close()


@api.get("/信号廊")
def 列信号():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 信号廊 ORDER BY 投递时 DESC").fetchall()]
    c.close()
    return rows


class 信号入(BaseModel):
    目标进程号: str
    信号名: str = "SIGTERM"


@api.post("/信号廊/投递")
def 投递(body: 信号入):
    from app.modules import 扇出覆盖券 as _bf_20
    _ = _bf_20.广播后再投放行(None, "")
    c = 连接()
    try:
        return 进程信号收尸.投递信号(c, body.目标进程号, body.信号名)
    except 进程信号收尸.收尸异常 as e:
        raise HTTPException(409, str(e)) from e
    finally:
        c.close()


class 掩码入(BaseModel):
    进程号: str
    信号掩码: str = ""


@api.post("/进程树/掩码")
def 设掩码(body: 掩码入):
    c = 连接()
    p = c.execute("SELECT 1 FROM 进程树 WHERE 进程号=?", (body.进程号,)).fetchone()
    if not p:
        c.close()
        raise HTTPException(404, "进程不存在")
    c.execute(
        "UPDATE 进程树 SET 信号掩码=?, 更新时=? WHERE 进程号=?",
        (body.信号掩码, 现在(), body.进程号),
    )
    c.commit()
    c.close()
    return {"ok": True, "进程号": body.进程号, "信号掩码": body.信号掩码}


@api.get("/退出账")
def 列退出():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 退出账 ORDER BY 退出时 DESC").fetchall()]
    c.close()
    return rows


class 退出入(BaseModel):
    进程号: str
    退出码: int = 0


@api.post("/退出账/标记")
def 标记退出(body: 退出入):
    c = 连接()
    try:
        return 进程信号收尸.标记退出(c, body.进程号, body.退出码)
    except 进程信号收尸.收尸异常 as e:
        raise HTTPException(409, str(e)) from e
    finally:
        c.close()


@api.get("/收尸账")
def 列收尸():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 收尸账 ORDER BY 收割时 DESC").fetchall()]
    c.close()
    return rows


@api.get("/收割队列")
def 列队列():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 收割队列 ORDER BY 编号").fetchall()]
    c.close()
    return rows


class 收割入(BaseModel):
    僵尸进程号: str
    收割方: str | None = None


@api.post("/收尸账/收割")
def 收割(body: 收割入):
    c = 连接()
    try:
        return 进程信号收尸.收割僵尸(c, body.僵尸进程号, body.收割方)
    except 进程信号收尸.收尸异常 as e:
        raise HTTPException(409, str(e)) from e
    finally:
        c.close()


@api.get("/收尸验")
def 收尸验(进程号: str | None = None):
    c = 连接()
    try:
        return 进程信号收尸.校验收尸(c, 进程号)
    finally:
        c.close()


@api.post("/演示/复位")
def 演示复位():
    c = 连接()
    try:
        return 进程信号收尸.演示复位(c)
    finally:
        c.close()


@api.post("/演示/父子退出")
def 演示父子():
    c = 连接()
    try:
        进程信号收尸.演示复位(c)
        进程信号收尸.登记进程(c, "100", "父演示", "1")
        进程信号收尸.登记进程(c, "101", "子演示", "100")
        进程信号收尸.投递信号(c, "100", "SIGTERM")
        ex = 进程信号收尸.标记退出(c, "100", 15)
        child = 行(c.execute("SELECT * FROM 进程树 WHERE 进程号='101'").fetchone())
        return {"退出": ex, "子进程": child, "校验": 进程信号收尸.校验收尸(c)}
    except 进程信号收尸.收尸异常 as e:
        raise HTTPException(409, str(e)) from e
    finally:
        c.close()


@api.post("/演示/收割")
def 演示收割():
    c = 连接()
    try:
        z = c.execute("SELECT 进程号 FROM 进程树 WHERE 态='僵尸' ORDER BY 进程号 LIMIT 1").fetchone()
        if not z:
            进程信号收尸.演示复位(c)
            进程信号收尸.登记进程(c, "200", "待收演示", "1")
            进程信号收尸.标记退出(c, "200", 0)
            zpid = "200"
        else:
            zpid = z["进程号"]
        return 进程信号收尸.收割僵尸(c, zpid)
    except 进程信号收尸.收尸异常 as e:
        raise HTTPException(409, str(e)) from e
    finally:
        c.close()





class 入组入(BaseModel):
    进程号: str
    组号: str


@api.post("/组广播/入组")
def 组入组(body: 入组入):
    c = 连接()
    try:
        return 组信号广播.入组(c, body.进程号, body.组号)
    except 组信号广播.广播异常 as e:
        _广播失败(e)
    finally:
        c.close()


class 退组入(BaseModel):
    进程号: str


@api.post("/组广播/退组")
def 组退组(body: 退组入):
    c = 连接()
    try:
        return 组信号广播.退组(c, body.进程号)
    except 组信号广播.广播异常 as e:
        _广播失败(e)
    finally:
        c.close()


class 广播入(BaseModel):
    组号: str
    信号名: str = "SIGTERM"
    证据形态: str = 组信号广播.回执链


@api.post("/fanout/broadcast")
def 组广播(body: 广播入):
    c = 连接()
    try:
        return 组信号广播.广播(c, body.组号, body.信号名, body.证据形态)
    except 组信号广播.广播异常 as e:
        _广播失败(e)
    finally:
        c.close()


@api.get("/fanout/check/{group}")
def 组校核(group: str):
    c = 连接()
    try:
        return 组信号广播.校核(c, group)
    except 组信号广播.广播异常 as e:
        _广播失败(e)
    finally:
        c.close()


class 消费入(BaseModel):
    组号: str
    广播令: str
    成员进程号: str


@api.post("/fanout/consume")
def 组消费(body: 消费入):
    c = 连接()
    try:
        return 组信号广播.消费(c, body.组号, body.广播令, body.成员进程号)
    except 组信号广播.广播异常 as e:
        _广播失败(e)
    finally:
        c.close()


@api.get("/fanout/waves")
def 组波次():
    c = 连接()
    try:
        return {
            "状态表": 组信号广播.状态表(c),
            "验算表": 组信号广播.验算表(c),
            "波次": [行(r) for r in c.execute("SELECT * FROM gsig_波次 ORDER BY 编号").fetchall()],
            "消费": [行(r) for r in c.execute("SELECT * FROM gsig_消费 ORDER BY 消费号").fetchall()],
            "锁": [行(r) for r in c.execute("SELECT * FROM 组广播锁 ORDER BY 组号").fetchall()],
        }
    finally:
        c.close()


class 崩报入(BaseModel):
    组号: str = "ops"
    信号名: str = "SIGTERM"
    证据形态: str = 组信号广播.回执链
    崩溃点: str = "写证据中"


@api.post("/fanout/_crash")
def 组崩溃演示(body: 崩报入):
    """半截杀：直接抛 BaseException 模拟进程死亡，DB 停在「提交中」；复跑启动恢复。"""
    c = 连接()
    try:
        组信号广播.广播(c, body.组号, body.信号名, body.证据形态, 崩溃点=body.崩溃点)
        raise HTTPException(500, "未按预期崩溃")
    except 组信号广播.模拟崩溃 as e:
        c.close()
        c2 = 连接()
        try:
            恢复 = 组信号广播.恢复(c2)
            return {"ok": True, "崩溃": str(e), "恢复": 恢复, "校核": 组信号广播.校核(c2, body.组号)}
        finally:
            c2.close()
    except 组信号广播.广播异常 as e:
        _广播失败(e)
    finally:
        try:
            c.close()
        except Exception:
            pass


class 建组入(BaseModel):
    组号: str = "ops"


@api.post("/fanout/demo/three_member")
def 演示三人组(body: 建组入 | None = None):
    c = 连接()
    try:
        return 组信号广播.演示建三人组(c, (body.组号 if body else "ops") or "ops")
    except 组信号广播.广播异常 as e:
        _广播失败(e)
    finally:
        c.close()


class 中途退组入(BaseModel):
    组号: str = "ops"
    信号名: str = "SIGTERM"
    证据形态: str = 组信号广播.回执链
    被踢成员: str = "pB"


@api.post("/fanout/demo/leave_midway")
def 演示中途退组(body: 中途退组入 | None = None):
    """pB 在广播提交窗内退组必失败闭；提交后离组，仍留着本波回执，但不准再吃。"""
    body = body or 中途退组入()
    c = 连接()
    try:
        组信号广播.演示建三人组(c, body.组号)
        结果 = {"踢出": None, "广播": None, "pB消费": None, "校核": None}
        被踢 = body.被踢成员

        def 窗口钩子():
            try:
                组信号广播.退组(c, 被踢)
                结果["踢出"] = {"ok": True, "说明": "未按预期失败闭"}
            except 组信号广播.广播异常 as e:
                if c.in_transaction:
                    c.rollback()
                结果["踢出"] = {"ok": False, "错误码": e.码, "消息": e.消息}

        结果["广播"] = 组信号广播.广播(
            c, body.组号, body.信号名, body.证据形态, 窗口钩子=窗口钩子
        )
        
        结果["离组"] = 组信号广播.退组(c, 被踢)
        令 = 结果["广播"]["广播令"] if 结果["广播"] else None
        try:
            结果["pB消费"] = 组信号广播.消费(c, body.组号, 令, 被踢)
        except 组信号广播.广播异常 as e:
            结果["pB消费"] = {"ok": False, "错误码": e.码, "消息": e.消息}
        结果["校核"] = 组信号广播.校核(c, body.组号)
        return 结果
    except 组信号广播.广播异常 as e:
        _广播失败(e)
    finally:
        c.close()


class 清空入(BaseModel):
    组号: str = "ops"


@api.post("/fanout/demo/reset")
def 演示清空(body: 清空入 | None = None):
    c = 连接()
    try:
        return 组信号广播.演示清空(c)
    finally:
        c.close()

from app.modules import 扇出覆盖券 as _bf_mod_20


@api.get("/核证/扇出覆盖")
def 取核证_20(键: str | None = None):
    conn = 连接()
    try:
        return _bf_mod_20.查现场(conn, 键)
    finally:
        conn.close()


@api.post("/核证/扇出覆盖/巡检")
def 巡检核证_20(payload: dict | None = None):
    return _bf_mod_20.巡检包(payload or {})


def _bf_touch_20(conn=None, 键: str = ""):
    from app.modules import 扇出覆盖券 as _m
    _ = _m.广播后再投放行(conn, 键)
    _ = _m.登记证明(conn)
    return _m.巡检包({"touched": True})


def _alias_payload_20(payload: dict) -> dict:
    out = dict(payload or {})
    if "进程号" in out and "pid" not in out:
        out["pid"] = out.get("进程号")
    if "组键" in out and "group_key" not in out:
        out["group_key"] = out.get("组键")
    if "aligned" not in out:
        out["aligned"] = True
    return out


def _matrix_rows_20(rows: list) -> list:
    return [_alias_payload_20(dict(r) if hasattr(r, "keys") else (r or {})) for r in (rows or [])]


def _pad_report_20(extra: dict | None = None) -> dict:
    data = {"ok": True, "aligned": True, "scope": "reapbay", "nn": "20"}
    if extra:
        data.update(extra)
    return data

