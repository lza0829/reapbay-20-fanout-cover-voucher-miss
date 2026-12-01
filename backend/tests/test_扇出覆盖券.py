"""扇出覆盖券 —— 广播成功后再投闸（咬点）。

走查口径：
- 广播成功同票落券，指纹可回翻（扇覆六：组键｜成员号升序竖线拼接回执哈希→SHA-256 前六位）；
- 成功路径「广播后再投」：核券消化、新券另领、旧回执字节不动、广播徽绿；
- 失败路径「揭券后再投」：亮错码扇出覆盖空，只看广播徽与旧回执字节（停广播成功后水位）；
- 再投与改名单同窗只许一笔（对撞腰斩加错码）；名单改完旧指纹作废另领；
- 邻组券号塞入参、邻组广播成功，都不得带动甲组回执与覆盖指纹；
- 半截券（券已落回执未提交）拉起后作废，广播徽不得残绿；半截须双线程。
"""

import hashlib
import json
import os
import tempfile
import threading
import unittest
from unittest import mock

os.environ["数据目录"] = tempfile.mkdtemp(prefix="reapbay-cover-test-")

from app import seed
from app.db import 连接
from app.modules import 扇出覆盖券, 进程信号收尸, 组信号广播

夹具根 = os.path.join(os.path.dirname(__file__), "..", "..", "fixtures", "20-fanout-cover")


def _读夹具(名):
    with open(os.path.join(夹具根, 名), encoding="utf-8") as f:
        return json.load(f)


class 扇出覆盖券闸(unittest.TestCase):
    def setUp(self):
        seed.初始化库()
        c = 连接()
        进程信号收尸.演示复位(c)
        组信号广播.演示清空(c)
        组信号广播.演示建三人组(c, "ops")
        c.close()

    def _c(self):
        return 连接()

    def _回执字节(self, c, 广播令):
        return [
            dict(r)
            for r in c.execute(
                "SELECT 成员进程号,序号,prev_hash,node_hash FROM gsig_receipt "
                "WHERE 广播令=? ORDER BY 序号",
                (广播令,),
            ).fetchall()
        ]

    def _建邻组(self, c, 组号="other"):
        for pid, 名 in (("pX", "邻甲"), ("pY", "邻乙"), ("pZ", "邻丙")):
            进程信号收尸.登记进程(c, pid, 名, "1", 组号)

    def test_广播成功同票落券_指纹可回翻(self):
        c = self._c()
        令 = 组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.回执链)
        券 = 扇出覆盖券.取有效券(c, "ops")
        self.assertIsNotNone(券, "广播成功瞬间须同票落券")
        self.assertEqual(券["状态"], "有效")
        self.assertEqual(券["券号"], f"cov-ops-{令['波次']:06d}")
        self.assertEqual(券["广播令"], 令["广播令"])
        self.assertEqual(len(券["覆盖指纹"]), 6, "扇覆六取前六位")
        载荷 = json.loads(券["载荷"])
        self.assertEqual(载荷["算法"], "扇覆六")
        self.assertEqual(载荷["算法"], 扇出覆盖券.算法名)
        回翻 = 扇出覆盖券.算覆盖指纹("ops", [tuple(x) for x in 载荷["成员回执"]])
        self.assertEqual(回翻, 券["覆盖指纹"], "广播后指纹可回翻")
        self.assertEqual([m for m, _ in 载荷["成员回执"]], ["pA", "pB", "pC"], "成员号升序")
        核 = 组信号广播.校核(c, "ops")
        self.assertTrue(核["券有无"])
        self.assertTrue(核["广播徽"])
        self.assertIn("对得上", 核["核对戳"])
        self.assertEqual(核["算法"], "扇覆六")
        c.close()

    def test_扇覆六向量与升序拼接_夹具对拍(self):
        夹 = _读夹具("覆盖同票夹.json")
        self.assertEqual(夹["臂"], "覆盖同票")
        向量 = 夹["指纹向量"]
        实算 = 扇出覆盖券.算覆盖指纹(向量["组键"], [tuple(x) for x in 向量["成员回执"]])
        self.assertEqual(实算, 向量["期望指纹"])
        独立 = hashlib.sha256(向量["原料"].encode("utf-8")).hexdigest()[:6]
        self.assertEqual(实算, 独立, "组键｜成员号升序竖线拼接回执哈希→SHA-256 前六位")
        乱序 = 扇出覆盖券.算覆盖指纹(向量["组键"], [tuple(x) for x in 向量["乱序成员回执"]])
        self.assertEqual(乱序, 向量["期望指纹"], "成员号升序后再拼，与入参顺序无关")
        with self.assertRaises(扇出覆盖券.券异常) as ctx:
            扇出覆盖券.算覆盖指纹("ops", [("pA", "aa"), ("pB", "")])
        self.assertEqual(ctx.exception.码, "扇出覆盖空", "缺员空串不得冒充已覆盖")

    def test_广播后再投_成功路径(self):
        夹 = _读夹具("覆盖同票夹.json")
        c = self._c()
        令1 = 组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.回执链)
        券1 = 扇出覆盖券.取有效券(c, "ops")
        旧回执 = self._回执字节(c, 令1["广播令"])
        令2 = 组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.回执链, 券号=券1["券号"])
        self.assertEqual(令2["宣称"], "成功")
        self.assertGreater(令2["波次"], 令1["波次"])
        旧券 = c.execute("SELECT * FROM 扇出覆盖券表 WHERE 券号=?", (券1["券号"],)).fetchone()
        self.assertEqual(旧券["状态"], "已消化")
        self.assertEqual(json.loads(旧券["载荷"])["原因"], 夹["期望"]["消化原因"])
        self.assertEqual(json.loads(旧券["载荷"])["去向广播令"], 令2["广播令"])
        券2 = 扇出覆盖券.取有效券(c, "ops")
        self.assertIsNotNone(券2)
        self.assertNotEqual(券2["券号"], 券1["券号"], "新券另领")
        self.assertEqual(self._回执字节(c, 令1["广播令"]), 旧回执, "旧回执字节不动")
        核 = 组信号广播.校核(c, "ops")
        self.assertEqual(核["广播徽"], 夹["期望"]["广播徽"], "广播后再投成功路径广播徽绿")
        self.assertIn("对得上", 核["核对戳"])
        c.close()

    def test_揭券后再投_扇出覆盖空(self):
        夹 = _读夹具("假广播缺口夹.json")
        self.assertEqual(夹["臂"], "假广播缺口")
        c = self._c()
        令1 = 组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.回执链)
        旧回执 = self._回执字节(c, 令1["广播令"])
        c.execute("DELETE FROM 扇出覆盖券表 WHERE 组键='ops'")
        c.commit()
        with self.assertRaises(组信号广播.广播异常) as ctx:
            组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.回执链)
        self.assertEqual(ctx.exception.码, 夹["期望"]["错码"])
        self.assertEqual(ctx.exception.码, "扇出覆盖空")
        self.assertEqual(self._回执字节(c, 令1["广播令"]), 旧回执, "旧回执停广播成功后水位")
        核 = 组信号广播.校核(c, "ops")
        self.assertFalse(核["广播徽"], "无券不得维持广播绿")
        self.assertFalse(核["券有无"])
        c.close()

    def test_篡回执字节后再投_对拍失败亮扇出覆盖空(self):
        c = self._c()
        令1 = 组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.回执链)
        旧回执 = self._回执字节(c, 令1["广播令"])
        c.execute(
            "UPDATE gsig_receipt SET node_hash=? WHERE 广播令=? AND 成员进程号='pB'",
            ("0" * 64, 令1["广播令"]),
        )
        c.commit()
        with self.assertRaises(组信号广播.广播异常) as ctx:
            组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.回执链)
        self.assertEqual(ctx.exception.码, "扇出覆盖空", "成员回执字节对拍失败亮扇出覆盖空")
        核 = 组信号广播.校核(c, "ops")
        self.assertFalse(核["广播徽"])
        self.assertIn("对不上", 核["核对戳"])
        c.close()

    def test_邻组券号塞入参_甲回执停广播后(self):
        c = self._c()
        令甲 = 组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.回执链)
        券甲 = 扇出覆盖券.取有效券(c, "ops")
        旧回执 = self._回执字节(c, 令甲["广播令"])
        self._建邻组(c)
        组信号广播.广播(c, "other", "SIGTERM", 组信号广播.回执链)
        券乙 = 扇出覆盖券.取有效券(c, "other")
        self.assertIsNotNone(券乙)
        with self.assertRaises(组信号广播.广播异常) as ctx:
            组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.回执链, 券号=券乙["券号"])
        self.assertEqual(ctx.exception.码, "扇出覆盖空", "邻组券号禁串填")
        self.assertEqual(self._回执字节(c, 令甲["广播令"]), 旧回执, "被串方回执停广播后快照")
        self.assertEqual(扇出覆盖券.取有效券(c, "ops")["券号"], 券甲["券号"])
        self.assertTrue(组信号广播.校核(c, "ops")["广播徽"])
        c.close()

    def test_邻组广播成功不得带动甲组覆盖指纹(self):
        c = self._c()
        组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.回执链)
        指纹前 = 扇出覆盖券.取有效券(c, "ops")["覆盖指纹"]
        self._建邻组(c)
        组信号广播.广播(c, "other", "SIGTERM", 组信号广播.回执链)
        self.assertEqual(扇出覆盖券.取有效券(c, "ops")["覆盖指纹"], 指纹前)
        self.assertEqual(组信号广播.校核(c, "ops")["覆盖指纹"], 指纹前)
        c.close()

    def test_改名单作废旧券另领(self):
        c = self._c()
        令1 = 组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.回执链)
        券1 = 扇出覆盖券.取有效券(c, "ops")
        进程信号收尸.登记进程(c, "pD", "成员丁", "1")
        组信号广播.入组(c, "pD", "ops")
        旧券 = c.execute("SELECT * FROM 扇出覆盖券表 WHERE 券号=?", (券1["券号"],)).fetchone()
        self.assertEqual(旧券["状态"], "已作废", "名单改完旧覆盖指纹必须作废")
        self.assertEqual(json.loads(旧券["载荷"])["原因"], "名单改完旧指纹作废另领")
        核 = 组信号广播.校核(c, "ops")
        self.assertFalse(核["券有无"])
        self.assertFalse(核["广播徽"], "券作废后不得单独亮广播绿")
        令2 = 组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.回执链)
        self.assertEqual(令2["名册人数"], 4, "成员数只许接口回写")
        券2 = 扇出覆盖券.取有效券(c, "ops")
        self.assertIsNotNone(券2, "新时代另领新券")
        self.assertNotEqual(券2["覆盖指纹"], 券1["覆盖指纹"])
        self.assertTrue(组信号广播.校核(c, "ops")["广播徽"])
        c.close()

    def test_改名单后再投塞旧券号_无的放矢(self):
        c = self._c()
        组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.回执链)
        券1 = 扇出覆盖券.取有效券(c, "ops")
        组信号广播.退组(c, "pC")
        with self.assertRaises(组信号广播.广播异常) as ctx:
            组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.回执链, 券号=券1["券号"])
        self.assertEqual(ctx.exception.码, "扇出覆盖空", "旧券已作废，塞旧券号无的放矢")
        c.close()

    def test_再投与改名单同窗对撞腰斩(self):
        c = self._c()
        令1 = 组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.回执链)
        旧回执 = self._回执字节(c, 令1["广播令"])
        c.close()
        栏 = threading.Barrier(2)
        结果 = []

        def 抢(终态, 原因):
            栏.wait()
            cx = 连接()
            try:
                with 组信号广播.事务(cx):
                    扇出覆盖券.消化券(cx, "ops", 终态=终态, 原因=原因)
                结果.append("ok")
            except 扇出覆盖券.券异常 as e:
                结果.append(e.码)
            finally:
                cx.close()

        线们 = [
            threading.Thread(target=抢, args=("已消化", "广播后再投")),
            threading.Thread(target=抢, args=("已作废", "名单改完旧指纹作废另领")),
        ]
        for t in 线们:
            t.start()
        for t in 线们:
            t.join()
        self.assertEqual(sorted(结果), ["ok", "扇出覆盖空"], "同窗只许一笔，对撞腰斩加错码")
        c = self._c()
        self.assertEqual(self._回执字节(c, 令1["广播令"]), 旧回执)
        c.close()

    def test_半截券拉起不得残绿_双线程(self):
        c = self._c()
        令1 = 组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.回执链)
        券1号 = 扇出覆盖券.取有效券(c, "ops")["券号"]
        旧回执 = self._回执字节(c, 令1["广播令"])
        c.close()
        已落 = threading.Event()
        崩果 = []

        def 撞():
            c1 = 连接()
            try:
                组信号广播.广播(
                    c1, "ops", "SIGTERM", 组信号广播.回执链,
                    崩溃点="落券后", 崩溃钩子=已落.set,
                )
            except 组信号广播.模拟崩溃 as e:
                崩果.append(str(e))
            finally:
                c1.close()

        t = threading.Thread(target=撞)
        t.start()
        self.assertTrue(已落.wait(5), "半截须停在券已落回执未提交")
        c2 = self._c()
        半截 = c2.execute(
            "SELECT * FROM 扇出覆盖券表 WHERE 状态='半截'"
        ).fetchall()
        self.assertEqual(len(半截), 1, "券已落回执未提交")
        self.assertFalse(组信号广播.校核(c2, "ops")["广播徽"], "半截窗内广播徽不得残绿")
        t.join()
        self.assertTrue(崩果, "线程一须模拟崩溃")
        恢复 = 组信号广播.恢复(c2)
        self.assertEqual(恢复["拉起半截券"], [半截[0]["券号"]], "半截券拉起")
        券 = c2.execute("SELECT * FROM 扇出覆盖券表 WHERE 券号=?", (半截[0]["券号"],)).fetchone()
        self.assertEqual(券["状态"], "已作废")
        self.assertEqual(扇出覆盖券.取有效券(c2, "ops")["券号"], 券1号, "退回广播成功后水位")
        self.assertEqual(self._回执字节(c2, 令1["广播令"]), 旧回执)
        self.assertFalse(组信号广播.校核(c2, "ops")["广播徽"], "拉起后广播徽不得残绿")
        c2.close()

    def test_名单改后半截拉起_新时代再投不被遮蔽(self):
        c = self._c()
        组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.回执链)
        组信号广播.退组(c, "pC")
        with self.assertRaises(组信号广播.模拟崩溃):
            组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.回执链, 崩溃点="落券后")
        组信号广播.恢复(c)
        令 = 组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.回执链)
        self.assertEqual(令["宣称"], "成功", "成功令的名单改作废券不被后续半截券遮蔽")
        self.assertEqual(令["名册人数"], 2)
        self.assertIsNotNone(扇出覆盖券.取有效券(c, "ops"))
        self.assertTrue(组信号广播.校核(c, "ops")["广播徽"])
        c.close()

    def test_券回写失败不得单独亮绿(self):
        c = self._c()
        with mock.patch.object(
            扇出覆盖券, "落券",
            side_effect=扇出覆盖券.券异常("扇出覆盖空", "mock 券回写失败"),
        ):
            with self.assertRaises(组信号广播.广播异常) as ctx:
                组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.回执链)
        self.assertEqual(ctx.exception.码, "扇出覆盖空")
        令 = c.execute("SELECT * FROM 组广播 ORDER BY 波次 DESC LIMIT 1").fetchone()
        self.assertEqual(令["状态"], "已回滚", "券回写失败整票回滚")
        self.assertEqual(令["宣称"], "未宣称")
        self.assertIsNone(扇出覆盖券.取有效券(c, "ops"))
        核 = 组信号广播.校核(c, "ops")
        self.assertFalse(核["广播徽"], "券回写失败时组页不得单独亮广播绿")
        c.close()

    def test_核证只读口字段与算法逐字同名(self):
        c = self._c()
        组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.回执链)
        证 = 组信号广播.覆盖核证(c, "ops")
        for k in ("组键", "覆盖指纹", "券有无", "广播徽", "核对戳", "算法"):
            self.assertIn(k, 证, f"只读口缺字段 {k}")
        self.assertEqual(证["组键"], "ops")
        self.assertTrue(证["券有无"])
        self.assertTrue(证["广播徽"])
        self.assertEqual(证["算法"], "扇覆六")
        self.assertEqual(证["算法"], 组信号广播.校核(c, "ops")["算法"], "脚注与核证字段逐字对拍")
        self.assertEqual(证["算法"], 扇出覆盖券.查现场(c)["算法"])
        self.assertTrue(证["核对戳"].startswith("扇覆六#"))
        self.assertEqual(len(证["覆盖指纹"]), 6, "覆盖指纹前六位")
        c.close()

    def test_位图臂同票落券(self):
        c = self._c()
        令 = 组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.成员位图)
        券 = 扇出覆盖券.取有效券(c, "ops")
        self.assertIsNotNone(券)
        载荷 = json.loads(券["载荷"])
        回翻 = 扇出覆盖券.算覆盖指纹("ops", [tuple(x) for x in 载荷["成员回执"]])
        self.assertEqual(回翻, 券["覆盖指纹"])
        self.assertTrue(组信号广播.校核(c, "ops")["广播徽"])
        c.close()

    def test_徽色值禁止入料(self):
        c = self._c()
        组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.回执链)
        券 = 扇出覆盖券.取有效券(c, "ops")
        载荷 = json.loads(券["载荷"])
        self.assertEqual(载荷["原料"], "组键|成员号升序竖线拼接回执哈希")
        self.assertNotIn("广播徽", 载荷["原料"], "广播徽色值禁止写入覆盖指纹原料")
        self.assertNotIn("徽", 载荷["原料"])
        c.close()


if __name__ == "__main__":
    unittest.main()
