# Reapbay · 收尸湾

系统与底层 · 操作系统/内核子系统模拟：进程树 → 信号投递 → 退出落账 → 僵尸收割 / 孤儿过继 → 收尸验互证。

- 前端 http://127.0.0.1:7300
- 接口 http://127.0.0.1:12300

## 组信号广播（02-group-signal-fanout）

组广播一旦对外标「成功」，当时在册的每个成员都必须有可核投递证据；成功宣称与成员空洞长期并存即为错（错误码 `FANOUT_HOLE`）。

- 齐集公式：已回执成员 / 广播瞬间名册人数；勾选框不算已投，只有链节点或位图置位算证据。
- 证据互斥两臂（每次广播只选其一）：
  - 回执链臂 `gsig_receipt`：每个成员一个节点，`prev_hash → node_hash` 滚动，组级哈希=链尾。
  - 位图臂 `gsig_bitpack`：名册顺序位物化进 BLOB，行含组号/波次/世代/成员序，消费只认置位。
- 硬约束：成员证据与宣称同票同成败；广播窗内入/退组抢锁失败闭；中途崩溃按广播前廊水位恢复，不留幽灵 `gsig-` 令；邻组禁借 `gsig-`；`gsig-` 波次只增不改。

接口：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/fanout/check/{group}` | 回组号、广播令、齐集比、证据形态、valid、空洞名单 |
| POST | `/fanout/broadcast` | `{组号,信号名,证据形态}` 提交一次组广播 |
| POST | `/fanout/consume` | `{组号,广播令,成员进程号}` 消费本波回执 |
| GET | `/fanout/waves` | 状态表 / 验算表（齐集差）/ 波次 / 消费 / 锁 |
| POST | `/fanout/demo/three_member` | 建组 pA/pB/pC |
| POST | `/fanout/demo/leave_midway` | 窗内退组失败闭，提交后 pB 离组且不准吃本波回执 |

夹具与脚本：

- `fixtures/02-group-signal-fanout/hash_receipt_spine/`、`fixtures/02-group-signal-fanout/member_bitpack/`：两臂期望值，脚本逐字节比对落库数据。
- `scripts/assert_fanout_no_hole.py`：进程内或 `--base http://127.0.0.1:12300` 跑全部不变量（缺链尾→灯灭、缺位包→消费拒绝，失败形态可分）。
- 前端「组广播」页：三列 宣称 / 齐集 / 证据灯；「进程树」显示组号；「收尸验」按组算齐集差。
