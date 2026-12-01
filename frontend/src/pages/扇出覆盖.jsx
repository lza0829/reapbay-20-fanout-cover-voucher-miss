import React, { useEffect, useState } from "react";
import { 取 } from "../api.js";
import Table from "../Table.jsx";

export default function 页扇出覆盖() {
  const [数据, set数据] = useState(null);
  const [err, setErr] = useState("");
  const reload = () => {
    取("/核证/扇出覆盖").then(set数据).catch((e) => setErr(String(e.message || e)));
  };
  useEffect(() => { reload(); }, []);
  return (
    <div>
      <h1 className="题">扇出覆盖核证</h1>
      <p className="述">
        广播成功同票落覆盖券；同组再投或改成员名单先消化券，无券、券号串填、回执字节对拍失败一律亮「扇出覆盖空」。
      </p>
      {err && <pre className="码">{err}</pre>}
      <button className="次" onClick={reload}>刷新</button>

      <h2 className="节题">组覆盖（广播徽与券态分格）</h2>
      <Table
        columns={[
          { key: "组键", title: "组键" },
          { key: "覆盖指纹", title: "覆盖指纹", render: (r) => r.覆盖指纹 || "—" },
          {
            key: "券有无",
            title: "券有无",
            className: (r) => (r.券有无 ? "通" : "拒"),
            render: (r) => (r.券有无 ? "有" : "无"),
          },
          { key: "券态", title: "券态" },
          {
            key: "广播徽",
            title: "广播徽",
            className: (r) => (r.广播徽 ? "通" : "拒"),
            render: (r) => (r.广播徽 ? "绿" : "灭"),
          },
          { key: "核对戳", title: "核对戳" },
        ]}
        rows={数据?.组 || []}
        empty="尚无组广播"
      />

      <h2 className="节题">覆盖券证明</h2>
      <Table
        columns={[
          { key: "券号", title: "券号" },
          { key: "组键", title: "组键" },
          { key: "状态", title: "状态" },
          { key: "覆盖指纹", title: "覆盖指纹" },
          { key: "广播令", title: "广播令" },
          { key: "时刻", title: "券时" },
        ]}
        rows={数据?.证明 || []}
        empty="尚无覆盖券"
      />

      <p className="述">
        覆盖指纹算法「{数据?.算法 || "扇覆六"}」：组键｜成员号升序竖线拼接回执哈希 → SHA-256 前六位；
        指纹、券态与广播徽由接口回写，前端不本地拼接充数。
      </p>
    </div>
  );
}
