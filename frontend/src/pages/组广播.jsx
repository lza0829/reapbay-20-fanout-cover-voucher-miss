import React, { useEffect, useState } from "react";
import { 取, 递 } from "../api.js";
import Table from "../Table.jsx";

const 形态 = ["回执链", "成员位图"];

export default function 组广播() {
  const [组号, set组号] = useState("ops");
  const [令, set令] = useState("");
  const [成员, set成员] = useState("pA");
  const [券号, set券号] = useState("");
  const [名单成员, set名单成员] = useState("pD");
  const [证据形态, set证据形态] = useState("回执链");
  const [数据, set数据] = useState(null);
  const [核, set核] = useState(null);
  const [消息, set消息] = useState("");
  const [err, setErr] = useState("");

  const reload = async (g = 组号) => {
    const [w, ck] = await Promise.all([取("/fanout/waves"), 取(`/fanout/check/${g}`)]);
    set数据(w);
    set核(ck);
  };

  useEffect(() => {
    reload().catch((e) => setErr(String(e.message || e)));
  }, []);

  const 跑 = async (fn, ok = "完成") => {
    setErr("");
    set消息("");
    try {
      const r = await fn();
      set消息(r?.消息 || ok);
      await reload();
      return r;
    } catch (e) {
      setErr(String(e.message || e));
      await reload();
    }
  };

  const 建组 = () => 跑(() => 递("/fanout/demo/three_member", { 组号 }), `已建组 ${组号}（pA/pB/pC）`);
  const 广播 = () =>
    跑(
      () => 递("/fanout/broadcast", { 组号, 信号名: "SIGTERM", 证据形态 }),
      "已广播并宣称成功"
    );
  const 再投 = () =>
    跑(
      () => 递("/fanout/broadcast", { 组号, 信号名: "SIGTERM", 证据形态, 券号: 券号 || null }),
      "再投完成：旧券消化、新券另领"
    );
  const 入组 = () =>
    跑(() => 递("/组广播/入组", { 进程号: 名单成员, 组号 }), `已改名单：${名单成员} 入 ${组号}`);
  const 退组 = () =>
    跑(() => 递("/组广播/退组", { 进程号: 名单成员 }), `已改名单：${名单成员} 退组`);
  const 中途 = () =>
    跑(
      () => 递("/fanout/demo/leave_midway", { 组号, 证据形态, 被踢成员: "pB" }),
      "中途退组演示完成"
    );
  const 消费 = () =>
    跑(
      () => 递("/fanout/consume", { 组号, 广播令: 令, 成员进程号: 成员 }),
      `已消费 ${成员}`
    );
  const 半截 = () =>
    跑(
      () => 递("/fanout/_crash", { 组号, 证据形态, 崩溃点: "写证据中" }),
      "半截崩溃并恢复"
    );
  const 清空 = () => 跑(() => 递("/fanout/demo/reset", { 组号 }), "已清演示证据");

  const 三列 = 核 ? [核] : [];
  const 波 = (数据?.波次 || []).map((w) => {
    const s = (数据?.状态表 || []).find((x) => x.广播令 === w.广播令) || {};
    return {
      ...w,
      证据形态: s.证据形态,
      宣称: s.宣称,
      齐集比: s.齐集比,
      证据灯: s.证据灯,
      链尾哈希: s.链尾哈希,
      位图哈希: s.位图哈希,
      失败形态: s.失败形态,
    };
  });

  return (
    <div>
      <h1 className="题">组广播</h1>
      <p className="述">
        组成功灯只认证据：广播宣称成功时，广播瞬间名册上每个成员都必须有可核投递证据（回执链节点或位图置位）。
        齐集比 = 已回执成员 / 广播瞬间名册人数；勾选框不算已投。广播成功同票落覆盖券；同组再投或改成员名单先消化券，无券亮「扇出覆盖空」。
      </p>
      {err && <pre className="码">{err}</pre>}
      {消息 && <pre className="码">{消息}</pre>}

      <div className="行">
        <input value={组号} onChange={(e) => set组号(e.target.value)} placeholder="组号" />
        <button className="次" onClick={建组}>建三人组</button>
        <button className="次" onClick={() => 取(`/fanout/check/${组号}`).then(set核)}>查核</button>
        <button className="次" onClick={清空}>清演示证据</button>
        <button className="主钮" onClick={半截}>半截崩溃并恢复</button>
      </div>

      <div className="行">
        <select value={证据形态} onChange={(e) => set证据形态(e.target.value)}>
          {形态.map((x) => (
            <option key={x} value={x}>{x}</option>
          ))}
        </select>
        <button className="主钮" onClick={广播}>组广播 SIGTERM</button>
        <button className="次" onClick={中途}>中途退组（踢 pB）</button>
      </div>

      <h2 className="节题">再投入口（核覆盖券）</h2>
      <div className="行">
        <input value={券号} onChange={(e) => set券号(e.target.value)} placeholder="覆盖券号 cov-组号-波次（可空）" />
        <button className="主钮" onClick={再投}>同组再投</button>
      </div>

      <h2 className="节题">改成员名单入口（与再投拆开跑）</h2>
      <div className="行">
        <input value={名单成员} onChange={(e) => set名单成员(e.target.value)} placeholder="成员进程号" />
        <button className="次" onClick={入组}>入组（旧券作废另领）</button>
        <button className="次" onClick={退组}>退组（旧券作废另领）</button>
      </div>

      <div className="行">
        <input value={令} onChange={(e) => set令(e.target.value)} placeholder="广播令 gsig-组号-波次" />
        <input value={成员} onChange={(e) => set成员(e.target.value)} placeholder="成员进程号" />
        <button className="次" onClick={消费}>消费回执</button>
      </div>

      <h2 className="节题">组成功灯 · 三列</h2>
      <Table
        columns={[
          { key: "组号", title: "组号" },
          { key: "广播令", title: "广播令" },
          { key: "证据形态", title: "证据形态" },
          { key: "宣称", title: "宣称" },
          {
            key: "齐集比",
            title: "齐集",
            render: (r) => `${r.已回执人数}/${r.名册人数} · ${(r.齐集比 * 100).toFixed(0)}%`,
          },
          {
            key: "证据灯",
            title: "证据灯",
            className: (r) => (r.证据灯 === "亮" ? "通" : "拒"),
            render: (r) => `${r.证据灯}${r.valid ? "" : `（${r.失败形态 || "无效"}）`}`,
          },
          {
            key: "广播徽",
            title: "广播徽",
            className: (r) => (r.广播徽 ? "通" : "拒"),
            render: (r) => (r.广播徽 ? "绿" : "灭"),
          },
          {
            key: "券态",
            title: "券态",
            className: (r) => (r.券有无 ? "通" : "拒"),
            render: (r) => r.券态,
          },
          {
            key: "覆盖指纹",
            title: "覆盖指纹",
            render: (r) => r.覆盖指纹 || "—",
          },
        ]}
        rows={三列}
        empty="该组尚无广播"
      />
      {核 && (核.空洞名单 || []).length > 0 && (
        <pre className="码">{`漏投名单：${核.空洞名单.join("、")}`}</pre>
      )}
      {核 && (
        <p className="述">
          覆盖指纹算法「{核.算法}」：组键｜成员号升序竖线拼接回执哈希 → SHA-256 前六位；
          当前指纹 {核.覆盖指纹 || "—"}；核对戳 {核.核对戳}。
          广播徽色值不入料；成员数、券态与指纹以接口回写为准，前端不本地加减、不本地拼接。
        </p>
      )}

      <h2 className="节题">gsig- 波次 · 回执链尾/位图哈希同屏</h2>
      <Table
        columns={[
          { key: "广播令", title: "广播令" },
          { key: "波次", title: "波次" },
          { key: "出波时", title: "出波时" },
          { key: "证据形态", title: "证据形态" },
          { key: "宣称", title: "宣称" },
          { key: "齐集比", title: "齐集比", render: (r) => (r.齐集比 ?? 0).toFixed(2) },
          { key: "证据灯", title: "证据灯", className: (r) => (r.证据灯 === "亮" ? "通" : "拒") },
          {
            key: "链尾哈希",
            title: "回执链尾哈希",
            render: (r) => r.链尾哈希 || "—",
          },
          {
            key: "位图哈希",
            title: "位图哈希",
            render: (r) => r.位图哈希 || "—",
          },
          { key: "失败形态", title: "失败形态", render: (r) => r.失败形态 || "—" },
        ]}
        rows={波}
      />

      <h2 className="节题">消费记录</h2>
      <Table
        columns={[
          { key: "消费号", title: "消费号" },
          { key: "广播令", title: "广播令" },
          { key: "成员进程号", title: "成员进程号" },
          { key: "证据形态", title: "证据形态" },
          { key: "证据摘要", title: "证据摘要" },
          { key: "消费时", title: "消费时" },
        ]}
        rows={数据?.消费 || []}
        empty="尚无消费"
      />
    </div>
  );
}
