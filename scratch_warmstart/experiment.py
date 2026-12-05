"""可复算实验：容量对照时三种旧流处理策略。

严格使用仓库内 fluxsluice 现有代码（compile/solve/Residual/decompose/certificate/cut），
不改动任何生产模块。用 python3 -I 运行：
    PYTHONPATH=/workspace python3 -I /workspace/scratch_warmstart/experiment.py
"""
import sys

sys.path.insert(0, "/workspace")

from fluxsluice.graph.compile import compile_graph
from fluxsluice.graph.identity import graph_id
from fluxsluice.graph.errors import InputError
from fluxsluice.engine.solve import solve
from fluxsluice.engine.residual import Residual
from fluxsluice.engine.search import explore, path_to
from fluxsluice.evidence.decompose import decompose
from fluxsluice.evidence.balance import conserved_value
from fluxsluice.evidence.cuts import cut
from fluxsluice.evidence.certificate import issue, verify


def build(name, nodes, edges):
    return compile_graph({
        "name": name, "nodes": nodes.split(), "source": "s", "sink": "t",
        "edges": [{"id": i, "tail": u, "head": v, "capacity": c} for i, u, v, c in edges],
    })


def warm_solve(graph, seed):
    """策略二/三的续算：把种子流灌入残量图后走与 solve() 完全相同的 BFS 主循环。"""
    residual = Residual(graph)
    assert set(residual.flow) == set(seed)
    residual.flow = dict(seed)
    value = conserved_value(graph, residual.flow)  # 种子必须本身合法，否则不允许续算
    history = []
    while True:
        parents = explore(residual, graph.source, graph.sink)
        path = path_to(parents, graph.sink)
        if not path:
            return value, residual.flow, tuple(sorted(parents)), len(history)
        units = min(arc.remaining(residual.flow) for arc in path)
        residual.push(path, units)
        value += units
        history.append((units, [(a.edge.id, a.direction) for a in path]))


def repair_by_decomposition(before_graph, graph, old_flow):
    """策略三：用现有 decompose 把旧流拆成 s-t 路径与环流，裁掉越界部分。

    分解在旧图上做（decompose 内含 0..旧容量 校验）；守恒只取决于拓扑与流量。
    只下调超上限边；按身份排序保证确定顺序。守恒由“整条路径/环同步减量”保持。
    返回 (修复后逐边流, 被裁掉的输送量, 被裁掉的环流量)。
    """
    parts = decompose(before_graph, old_flow)
    flow = dict.fromkeys(old_flow, 0)
    cut_value, cut_cycles = 0, 0
    cap = {e.id: e.capacity for e in graph.edges}
    for part in parts["paths"] + parts["cycles"]:
        used = min(part["units"], *(cap[e] - flow[e] for e in part["edges"]))
        for e in part["edges"]:
            flow[e] += used
        if part in parts["paths"]:
            cut_value += part["units"] - used
        else:
            cut_cycles += part["units"] - used
    conserved_value(graph, flow)  # 修复结果必须通过现有守恒/边界校验
    return flow, cut_value, cut_cycles


def naive_clip(graph, old_flow):
    """反例：逐边硬截断，检查守恒是否被破坏。"""
    cap = {e.id: e.capacity for e in graph.edges}
    clipped = {e: min(f, cap[e]) for e, f in old_flow.items()}
    try:
        conserved_value(graph, clipped)
        return "碰巧守恒"
    except InputError as exc:
        return f"被现有校验拒绝：{exc}"


def show(title):
    print("\n" + "=" * 78 + "\n" + title + "\n" + "=" * 78)


# ---------------------------------------------------------------- 图 A：扩容+降容，旧值不变但逐边流失效
# p1 旧容量为 0，a 的全部来流必经 cross(b->a)，故 cross 满载 2；p1 扩容后 a 有了独立来源。
A_before = build("图A-旧", "s a b t", [
    ("p1", "s", "a", 0), ("p2", "s", "b", 4),
    ("cross", "b", "a", 2),
    ("p3", "a", "t", 4), ("p4", "b", "t", 2),
])
A_after = build("图A-新", "s a b t", [
    ("p1", "s", "a", 1), ("p2", "s", "b", 4),       # p1 扩容 0 -> 1（零容量边合法）
    ("cross", "b", "a", 1),                          # cross 降容 2 -> 1
    ("p3", "a", "t", 4), ("p4", "b", "t", 2),
])

show("图 A：同时扩容(p1:0→1)与降容(cross:2→1)，最大流值保持 4，旧逐边流失效")
sol_a = solve(A_before)
print("旧图 BFS 解：value =", sol_a.value, " flow =", sol_a.flow)
print("旧图最小割：", cut(A_before, sol_a.source_side))
print("新图地址 =", graph_id(A_after)[:16], "... 旧图地址 =", graph_id(A_before)[:16], "...（容量改名即改地址）")
over = [e.id for e in A_after.edges if sol_a.flow[e.id] > e.capacity]
print("旧流对新图越界边：", over)

# 策略一：照旧重算
cold = solve(A_after)
print("\n[策略一 重算]      value =", cold.value, " flow =", cold.flow,
      " 增广次数 =", len(cold.steps))

# 策略二：仅当旧流仍可行才续算 —— 本例不可行，必须回退
print("[策略二 可行性门]   旧流可行？", not over, "→ 不能续算，回退到重算")

# 策略三：先修复再续算
repaired, dropped, dropped_cycles = repair_by_decomposition(A_before, A_after, sol_a.flow)
print("\n[策略三 修复]      裁掉的 s-t 净输送 =", dropped, " 环流 =", dropped_cycles)
print("修复后种子流 =", repaired)
wv, wf, wside, waug = warm_solve(A_after, repaired)
print("[策略三 续算]      value =", wv, " flow =", wf, " 续算增广次数 =", waug,
      " 源侧 =", list(wside))
print("修复后续算与重算同值？", wv == cold.value, " 且通过守恒/边界？",
      conserved_value(A_after, wf) == cold.value)
print("逐边硬截断的后果：", naive_clip(A_after, sol_a.flow))

# 证书边界
cert_a = issue(A_before, sol_a)
print("\n旧证书对旧图 verify：", verify(cert_a)[1])
try:
    verify({**cert_a, "graph": A_after.document(), "graph_id": graph_id(A_after)})
except InputError as exc:
    print("旧流+旧割搬到新图 verify 失败：", exc)
new_cert = issue(A_after, cold)
print("按重算解重新签发证书 verify：", verify(new_cert)[1])
warm_cert = {"format": new_cert["format"], "graph": A_after.document(),
             "graph_id": graph_id(A_after), "value": wv, "flow": wf, "source_side": list(wside)}
print("按续算解(不同最优流/割)签发证书 verify：", verify(warm_cert)[1],
      " 割 =", cut(A_after, wside)["outgoing"])


# ---------------------------------------------------------------- 图 B：旧流仍合法但失去最优性
B_before = build("图B-旧", "s a b t", [
    ("p1", "s", "a", 2), ("p2", "s", "b", 2),
    ("p3", "a", "t", 2), ("p4", "b", "t", 2),
])
B_after = build("图B-新", "s a b t", [
    ("p1", "s", "a", 4), ("p2", "s", "b", 2),       # p1 扩容 2 -> 4
    ("p3", "a", "t", 4), ("p4", "b", "t", 2),       # p3 扩容 2 -> 4
])

show("图 B：只扩容，旧流逐边仍合法，但不再最优（4 → 6）")
sol_b = solve(B_before)
print("旧图解：value =", sol_b.value, " flow =", sol_b.flow, " 割 =",
      cut(B_before, sol_b.source_side)["outgoing"], "容量",
      cut(B_before, sol_b.source_side)["capacity"])
over_b = [e.id for e in B_after.edges if sol_b.flow[e.id] > e.capacity]
print("旧流对新图越界边：", over_b, "（可行性门通过）")
cold_b = solve(B_after)
print("\n[策略一 重算]      value =", cold_b.value, " flow =", cold_b.flow,
      " 增广次数 =", len(cold_b.steps))
wv_b, wf_b, wside_b, waug_b = warm_solve(B_after, sol_b.flow)
print("[策略二 直接续算]  value =", wv_b, " flow =", wf_b,
      " 仅需增广次数 =", waug_b, " 源侧 =", list(wside_b))
print("续算达到重算最优值？", wv_b == cold_b.value)

cert_b = issue(B_before, sol_b)
try:
    verify({**cert_b, "graph": B_after.document(), "graph_id": graph_id(B_after)})
except InputError as exc:
    print("\n旧证书搬到新图 verify 失败：", exc)
old_cut_on_new = cut(B_after, sol_b.source_side)
print("旧源侧", list(sol_b.source_side), "在新图上的割容量 =", old_cut_on_new["capacity"],
      f"（仍是合法上界，但不再夹紧：旧值 {sol_b.value} < 新割容量 {old_cut_on_new['capacity']}）")
new_cert_b = issue(B_after, cold_b)
print("重算后新证书 verify：", verify(new_cert_b)[1])


# ---------------------------------------------------------------- 图 C：越界只发生在环流上，净输送不变
C_before = build("图C-旧", "s a b t", [
    ("p1", "s", "a", 2), ("p2", "a", "t", 2),
    ("ab", "a", "b", 2), ("ba", "b", "a", 2),
])
C_after = build("图C-新", "s a b t", [
    ("p1", "s", "a", 2), ("p2", "a", "t", 2),
    ("ab", "a", "b", 1), ("ba", "b", "a", 2),       # ab 降容 2 -> 1
])

show("图 C：越界边只承载环流；修复不改净输送，但逐边流和分解仍须重算")
sol_c = solve(C_before)
cyclic = {"p1": 2, "p2": 2, "ab": 2, "ba": 2}      # 合法最优流 2 加 a-b 环流 2，verify 也接受等价流
print("带环流旧流守恒值 =", conserved_value(C_before, cyclic), " 分解 =", decompose(C_before, cyclic))
print("对新图越界边：", [e.id for e in C_after.edges if cyclic[e.id] > e.capacity])
seed_c, drop_c, cyc_c = repair_by_decomposition(C_before, C_after, cyclic)
print("修复后种子 =", seed_c, " 裁掉净输送", drop_c, " 裁掉环流", cyc_c,
      "→ 守恒值仍为", conserved_value(C_after, seed_c))
print("结论：可行性门看 0..容量 即可发现越界；即使净输送不变，逐边流/路径分解/证书都不能原样复用")


# ---------------------------------------------------------------- 成本汇总
show("三种策略成本对照（BFS 增广次数；修复另计分解成本）")
print(f"图A 重算={len(cold.steps)}  可行性门=O(边数)判定后回退重算  修复+续算=分解1次 + 续算{waug}次")
print(f"图B 重算={len(cold_b.steps)}  直接续算={waug_b}次（旧流作为下界零成本继承）")

# 回放身份：前缀步数依赖具体增广序列
print("\n回放前缀身份检查：")
print("  图A 重算 step_count =", len(cold.steps), "；续算没有共享前缀（种子不是从新图零流推出）")
print("  图B 重算 step_count =", len(cold_b.steps), "；续算只产生", waug_b, "个后续动作，旧 step 属于旧图地址")
