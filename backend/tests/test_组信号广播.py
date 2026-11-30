import os
import tempfile
import unittest

os.environ["数据目录"] = tempfile.mkdtemp(prefix="reapbay-fanout-test-")

from app import seed
from app.db import 连接
from app.modules import 进程信号收尸, 组信号广播


class T(unittest.TestCase):
    def setUp(self):
        seed.初始化库()
        c = 连接()
        进程信号收尸.演示复位(c)
        组信号广播.演示清空(c)
        组信号广播.演示建三人组(c, "ops")
        c.close()

    def _c(self):
        return 连接()

    def test_回执链齐集才点灯(self):
        c = self._c()
        组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.回执链)
        核 = 组信号广播.校核(c, "ops")
        self.assertTrue(核["valid"])
        self.assertEqual(核["齐集比"], 1.0)
        self.assertEqual(核["证据灯"], "亮")
        c.close()

    def test_缺链尾灯灭且失败形态可分(self):
        c = self._c()
        令 = 组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.回执链)
        c.execute("DELETE FROM gsig_receipt WHERE 广播令=? AND 成员进程号='pC'", (令["广播令"],))
        c.commit()
        核 = 组信号广播.校核(c, "ops")
        self.assertFalse(核["valid"])
        self.assertEqual(核["失败形态"], "链尾缺失")
        self.assertEqual(核["空洞名单"], ["pC"])
        c.close()

    def test_缺位图消费拒绝(self):
        c = self._c()
        令 = 组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.成员位图)
        c.execute("DELETE FROM gsig_bitpack WHERE 广播令=?", (令["广播令"],))
        c.commit()
        核 = 组信号广播.校核(c, "ops")
        self.assertEqual(核["失败形态"], "位图缺失")
        with self.assertRaises(组信号广播.广播异常):
            组信号广播.消费(c, "ops", 令["广播令"], "pA")
        c.close()

    def test_窗内退组失败闭(self):
        c = self._c()
        结果 = {}

        def 钩子():
            try:
                组信号广播.退组(c, "pB")
                结果["r"] = "ok"
            except 组信号广播.广播异常 as e:
                if c.in_transaction:
                    c.rollback()
                结果["r"] = e.码

        组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.回执链, 窗口钩子=钩子)
        self.assertEqual(结果["r"], 组信号广播.错误码)
        self.assertTrue(组信号广播.校核(c, "ops")["valid"])
        c.close()

    def test_邻组禁借令(self):
        c = self._c()
        令 = 组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.回执链)
        with self.assertRaises(组信号广播.广播异常):
            组信号广播.消费(c, "other", 令["广播令"], "pA")
        c.close()

    def test_崩溃恢复无幽灵令(self):
        c = self._c()
        with self.assertRaises(组信号广播.模拟崩溃):
            组信号广播.广播(c, "ops", "SIGTERM", 组信号广播.回执链, 崩溃点="写证据中")
        组信号广播.恢复(c)
        幽灵 = c.execute(
            "SELECT COUNT(*) n FROM 信号廊 WHERE 令号 LIKE 'gsig-%.%' "
            "AND SUBSTR(令号,1,INSTR(令号,'.')-1) NOT IN (SELECT 广播令 FROM 组广播 WHERE 状态='成功')"
        ).fetchone()["n"]
        self.assertEqual(幽灵, 0)
        self.assertFalse(组信号广播.校核(c, "ops")["valid"])
        c.close()


if __name__ == "__main__":
    unittest.main()
