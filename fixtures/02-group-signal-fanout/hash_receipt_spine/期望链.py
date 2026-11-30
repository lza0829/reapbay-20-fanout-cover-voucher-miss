"""组信号广播 · 回执链臂夹具。

链节点 gsig_receipt 用 prev_hash → node_hash 滚动：
  创世 = sha256("gsig-genesis|组号|广播令|波次|前波链尾")
  node_i = sha256("prev|广播令|组号|波次|序号|成员进程号")
组级哈希 = 链尾哈希。缺任一节点 → 齐集比 < 1 → 整票撤回，组成功灯灭。
"""

组号 = "ops"
波次 = 1
广播令 = "gsig-ops-000001"
前波链尾 = ""
名册 = ["pA", "pB", "pC"]


def 期望节点(名册=名册, 组号=组号, 波次=波次, 广播令=广播令, 前波链尾=前波链尾):
    import hashlib

    def sha(s):
        return hashlib.sha256(s.encode("utf-8")).hexdigest()

    创世 = sha(f"gsig-genesis|{组号}|{广播令}|{波次}|{前波链尾}")
    节点 = []
    prev = 创世
    for i, m in enumerate(名册):
        node = sha(f"{prev}|{广播令}|{组号}|{波次}|{i}|{m}")
        节点.append({"序号": i, "成员进程号": m, "prev_hash": prev, "node_hash": node})
        prev = node
    return {"创世": 创世, "节点": 节点, "组级哈希": prev, "链尾哈希": prev}
