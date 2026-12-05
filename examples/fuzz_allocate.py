"""在随机小图上穷举核对多端分配。

逐一枚举送达向量，独立算出保底可行性、联合可保上限、最大总量与
比例字典序最优列，再与 allocate 的结果对照。运行：

    python3 -m examples.fuzz_allocate [轮数]
"""
import random
import sys
from fractions import Fraction
from itertools import product

from fluxsluice.engine.allocate import _feasible_flow, allocate
from fluxsluice.graph.compile import compile_graph
from fluxsluice.graph.demands import compile_receivers


def random_case(rng):
    nodes = ["s"] + [f"n{i}" for i in range(rng.randint(0, 3))]
    receiver_nodes = [f"r{i}" for i in range(rng.randint(2, 4))]
    all_nodes = nodes + receiver_nodes
    edges = []
    # 主干：每个非源节点从某个先行节点连入，保证多数实例保底可行
    for k, node in enumerate(all_nodes[1:]):
        tail = rng.choice(all_nodes[:1 + k])
        edges.append({"id": f"b{k}", "tail": tail, "head": node,
                      "capacity": rng.randint(1, 4)})
    for k in range(rng.randint(0, 6)):
        tail = rng.choice(all_nodes)
        head = rng.choice(all_nodes)
        if tail != head:
            edges.append({"id": f"e{k}", "tail": tail, "head": head,
                          "capacity": rng.randint(0, 3)})
    graph = compile_graph({"name": "fuzz", "source": "s", "sink": receiver_nodes[0],
                           "nodes": all_nodes, "edges": edges})
    raw = []
    for node in receiver_nodes:
        guarantee = rng.randint(0, 2)
        raw.append({"node": node, "guarantee": guarantee,
                    "limit": guarantee + rng.randint(0, 3)})
    return graph, compile_receivers(graph, raw)


def brute_force(graph, receivers):
    """返回 (保底可行, 联合可保上限, 最大总量, 最优比例列)。"""
    nodes = [r.node for r in receivers]
    joint_max = 0
    best_total = -1
    best_ladder = None
    for combo in product(*(range(r.limit + 1) for r in receivers)):
        floors = dict(zip(nodes, combo))
        if _feasible_flow(graph, receivers, floors, floors, sum(combo)) is None:
            continue
        joint_max = max(joint_max, sum(min(x, r.guarantee)
                                       for x, r in zip(combo, receivers)))
        if any(x < r.guarantee for x, r in zip(combo, receivers)):
            continue
        ladder = sorted(Fraction(x - r.guarantee, r.demand)
                        for x, r in zip(combo, receivers) if r.demand)
        total = sum(combo)
        if total > best_total or (total == best_total and
                                  (best_ladder is None or ladder > best_ladder)):
            best_total, best_ladder = total, ladder
    return best_total >= 0, joint_max, best_total, best_ladder


def check(seed):
    graph, receivers = random_case(random.Random(seed))
    result = allocate(graph, receivers)
    feasible, joint_max, total, ladder = brute_force(graph, receivers)
    if not feasible:
        assert result["status"] == "infeasible", (seed, result)
        assert result["joint_max"] == joint_max, (seed, result, joint_max)
        return "infeasible"
    assert result["status"] == "ok", (seed, result)
    assert result["total"] == total, (seed, result, total)
    mine = sorted(Fraction(*row["ratio"]) for row in result["ladder"])
    assert mine == ladder, (seed, result, ladder)
    flow = result["flow"]
    balance = dict.fromkeys(graph.nodes, 0)
    for edge in graph.edges:
        units = flow[edge.id]
        assert 0 <= units <= edge.capacity, (seed, edge, units)
        balance[edge.tail] -= units
        balance[edge.head] += units
    delivered = {row["node"]: row["delivered"] for row in result["receivers"]}
    for node in graph.nodes:
        expect = delivered.get(node, -result["total"] if node == graph.source else 0)
        assert balance[node] == expect, (seed, node, balance, delivered)
    return "ok"


def main():
    rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    tally = {}
    for seed in range(rounds):
        outcome = check(seed)
        tally[outcome] = tally.get(outcome, 0) + 1
    print(f"核对 {rounds} 个随机实例：{tally}")


if __name__ == "__main__":
    main()
