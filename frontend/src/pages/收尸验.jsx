import React, { useEffect, useState } from "react";
import { 取 } from "../api.js";
import Table from "../Table.jsx";

export default function 收尸验() {
  const [v, setV] = useState(null);
  const [扇, set扇] = useState(null);
  const [err, setErr] = useState("");
  const reload = async () => {
    setV(await 取("/收尸验"));
    set扇(await 取("/fanout/waves"));
  };
  useEffect(() => {
    reload().catch((e) => setErr(String(e.message || e)));
  }, []);
  const 摘要 = v
    ? [
        { 项: "valid", 值: String(v.valid) },
        { 项: "口径", 值: v.口径 },
        { 项: "僵尸数", 值: v.僵尸数 },
        { 项: "待收数", 值: v.待收数 },
      ]
    : [];
  const 幽灵 = (v?.幽灵僵尸无队 || []).map((x) => ({ 进程号: x }));
  const 多队 = (v?.队列无对应僵尸 || []).map((x) => ({ 进程号: x }));
  return (
    <div>
      <h1 className="题">收尸验</h1>
      <p className="述">核对僵尸态与收割队列同票：幽灵僵尸无队 / 队列无对应僵尸 → valid=false。</p>
      {err && <pre className="码">{err}</pre>}
      <div className="行">
        <button className="次" onClick={reload}>
          刷新
        </button>
      </div>
      <h2 className="节题">校验摘要</h2>
      <Table
        columns={[
          { key: "项", title: "项" },
          {
            key: "值",
            title: "值",
            className: (r) => (r.项 === "valid" ? (r.值 === "true" ? "通" : "拒") : ""),
          },
        ]}
        rows={摘要}
        empty="尚未校验"
      />
      <h2 className="节题">幽灵僵尸无队</h2>
      <Table columns={[{ key: "进程号", title: "进程号" }]} rows={幽灵} empty="无" />
      <h2 className="节题">队列无对应僵尸</h2>
      <Table columns={[{ key: "进程号", title: "进程号" }]} rows={多队} empty="无" />
      <h2 className="节题">组广播齐集验算（收尸验算齐集差）</h2>
      <p className="述">每组按最新广播重算：齐集差 = 名册人数 − 已回执成员数；链尾或位图任一缺失都会让差大于 0。广播徽与券态分格：徽绿须证据齐且覆盖券有效对拍得上。</p>
      <Table
        columns={[
          { key: "组号", title: "组号" },
          { key: "广播令", title: "广播令" },
          { key: "证据形态", title: "证据形态", render: (r) => r.证据形态 || "—" },
          { key: "名册人数", title: "名册人数" },
          { key: "已回执人数", title: "已回执人数" },
          {
            key: "齐集差",
            title: "齐集差",
            className: (r) => (r.齐集差 === 0 && r.valid ? "通" : "拒"),
          },
          { key: "空洞名单", title: "漏投名单", render: (r) => (r.空洞名单 || []).join("、") || "无" },
          {
            key: "证据灯",
            title: "证据灯",
            className: (r) => (r.证据灯 === "亮" ? "通" : "拒"),
            render: (r) => `${r.证据灯}${r.失败形态 ? `（${r.失败形态}）` : ""}`,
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
          { key: "覆盖指纹", title: "覆盖指纹", render: (r) => r.覆盖指纹 || "—" },
        ]}
        rows={扇?.验算表 || []}
        empty="尚无组广播"
      />
    </div>
  );
}
