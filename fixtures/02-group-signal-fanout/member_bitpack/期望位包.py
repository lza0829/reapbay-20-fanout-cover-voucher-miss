"""组信号广播 · 位图臂夹具。

位包 gsig_bitpack 用 BLOB 位：名册顺序位 i 落在 位图[i//8] 的第 i%8 位。
成员位图行含 组号、波次、世代、位图长、成员序；投递消费只认位图置位。
"""

组号 = "ops"
波次 = 1
广播令 = "gsig-ops-000001"
名册 = ["pA", "pB", "pC"]


def 期望位图(名册=名册):
    n = len(名册)
    buf = bytearray((n + 7) // 8)
    for i in range(n):
        buf[i // 8] |= 1 << (i % 8)
    return bytes(buf)


def 清位(位图: bytes, idx: int) -> bytes:
    b = bytearray(位图)
    b[idx // 8] &= ~(1 << (idx % 8)) & 0xFF
    return bytes(b)
