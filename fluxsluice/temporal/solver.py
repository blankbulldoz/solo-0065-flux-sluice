"""时间展开整数最大流（Dinic）与可核对计划报告。

求解结果同时给出：

- ``flow_schedule``：按原边标识与发运时刻对齐的整数流量（每个输入班次都有一行）；
- ``inventory_segments`` / ``inventory_intervals``：各点库存区间，稀疏计划把
  相邻且库存不变的等待段合并；
- ``empty_window_crossings``：库存弧跨越无班次空窗的证据；
- ``deadline_arrivals``：恰好在截止时刻到达且实际发运的班次；
- ``proof``：残量可达源侧（时间展开标签）、逐跨割弧清单项与割容量，
  与送达量相等即由最大流最小割给出最优性依据。
"""

import sys
from collections import deque

from .model import CERT_FORMAT, digest
from .network import K_LABEL, S_LABEL, build_expanded

sys.setrecursionlimit(1_000_000)


class Dinic:
    def __init__(self, n):
        self.n = n
        self.graph = [[] for _ in range(n)]

    def add_arc(self, fr, to, capacity):
        fwd = [to, len(self.graph[to]), capacity]
        rev = [fr, len(self.graph[fr]), 0]
        self.graph[fr].append(fwd)
        self.graph[to].append(rev)
        return fwd

    def max_flow(self, source, sink):
        total = 0
        huge = 10**30
        while True:
            level = [-1] * self.n
            level[source] = 0
            queue = deque([source])
            while queue:
                v = queue.popleft()
                for edge in self.graph[v]:
                    to, _rev, residual = edge
                    if residual > 0 and level[to] < 0:
                        level[to] = level[v] + 1
                        queue.append(to)
            if level[sink] < 0:
                return total
            iterator = [0] * self.n

            def dfs(v, pushed):
                if v == sink:
                    return pushed
                while iterator[v] < len(self.graph[v]):
                    edge = self.graph[v][iterator[v]]
                    to, rev_index, residual = edge
                    if residual > 0 and level[to] == level[v] + 1:
                        sent = dfs(to, min(pushed, residual))
                        if sent:
                            edge[2] -= sent
                            self.graph[to][rev_index][2] += sent
                            return sent
                    iterator[v] += 1
                return 0

            while True:
                sent = dfs(source, huge)
                if not sent:
                    break
                total += sent

    def residual_reachable(self, source):
        seen = {source}
        queue = deque([source])
        while queue:
            v = queue.popleft()
            for edge in self.graph[v]:
                to, _rev, residual = edge
                if residual > 0 and to not in seen:
                    seen.add(to)
                    queue.append(to)
        return seen


def solve_expanded(network):
    """在展开网络上求最大流，并把正向弧句柄回填到 ArcRecord。"""
    dinic = Dinic(len(network.labels))
    for arc in network.arcs:
        arc.fwd = dinic.add_arc(network.index[arc.fr_label],
                                network.index[arc.to_label], arc.cap)
    value = dinic.max_flow(network.s, network.k)
    reachable_idx = dinic.residual_reachable(network.s)
    return value, reachable_idx, dinic


def _merge_intervals(segments):
    """把同一节点相邻、库存金额相同的等待段合并为一个区间。"""
    by_node = {}
    for seg in segments:
        by_node.setdefault(seg["node"], []).append(seg)
    merged = []
    for node, segs in by_node.items():
        segs.sort(key=lambda s: (s["from"], s["to"]))
        for seg in segs:
            if seg["amount"] <= 0:
                continue
            if merged and merged[-1]["node"] == node and merged[-1]["end"] == seg["from"] \
                    and merged[-1]["amount"] == seg["amount"]:
                merged[-1]["end"] = seg["to"]
            else:
                merged.append({"node": node, "start": seg["from"],
                               "end": seg["to"], "amount": seg["amount"]})
    merged.sort(key=lambda item: (item["node"], item["start"], item["end"]))
    return merged


def solve_plan(plan):
    network = build_expanded(plan)
    value, reachable_idx, _dinic = solve_expanded(network)
    reachable_labels = {network.labels[i] for i in reachable_idx}

    # ---- 逐班次流量（按原边 + 发运时刻）----
    flow_schedule = {edge.id: {str(shift.time): 0 for shift in edge.shifts}
                     for edge in plan.edges}
    shift_rows = []
    deliveries_by_time = {}
    deadline_rows = []
    outside = []
    ignored_sink = []

    shift_flow = {}
    for arc in network.arcs:
        if arc.kind != "shift":
            continue
        d = arc.descriptor
        flow = arc.flow()
        shift_flow[(d["edge"], d["departure"])] = flow
        flow_schedule[d["edge"]][str(d["departure"])] = flow
        row = {
            "edge": d["edge"], "tail": d["tail"], "head": d["head"],
            "departure": d["departure"], "transit": d["transit"],
            "arrival": d["arrival"], "capacity": d["capacity"], "flow": flow,
            "arrives_by_deadline": True,
        }
        shift_rows.append(row)
        if d["head"] == plan.sink and flow > 0:
            deliveries_by_time[str(d["arrival"])] = \
                deliveries_by_time.get(str(d["arrival"]), 0) + flow
        if d["arrival"] == plan.deadline and flow > 0:
            deadline_rows.append(row)

    for edge in plan.edges:
        for shift in edge.shifts:
            arrival = edge.arrival(shift)
            if arrival > plan.deadline:
                outside.append({
                    "edge": edge.id, "departure": shift.time, "transit": edge.transit,
                    "arrival": arrival, "capacity": shift.capacity,
                    "reason": "到达时刻晚于截止时刻，不计入送达",
                })
                flow_schedule[edge.id][str(shift.time)] = 0
            if edge.tail == plan.sink:
                ignored_sink.append({
                    "edge": edge.id, "departure": shift.time, "transit": edge.transit,
                    "arrival": arrival, "capacity": shift.capacity,
                    "reason": "汇点为累计终点，从汇点发出的班次不进入送达网络",
                })

    delivered = sum(deliveries_by_time.values())
    if delivered != value:
        raise RuntimeError(f"内部一致性错误：汇点累计 {delivered} 与最大流 {value} 不一致")

    # ---- 库存段与合并区间 ----
    segments = []
    for arc in network.arcs:
        if arc.kind != "inventory":
            continue
        d = arc.descriptor
        amount = arc.flow()
        segments.append({
            "node": d["node"], "from": d["from"], "to": d["to"],
            "amount": amount, "capacity": d["capacity"],
        })
    positive_segments = [s for s in segments if s["amount"] > 0]
    intervals = _merge_intervals(positive_segments)

    empty_crossings = []
    for seg in positive_segments:
        span = seg["to"] - seg["from"]
        if span >= 2:
            empty_crossings.append({
                "node": seg["node"], "start": seg["from"], "end": seg["to"],
                "amount": seg["amount"], "capacity": seg["capacity"],
                "empty_moments": span - 1,
                "note": "相邻相关时刻之间无该节点的发运/到达班次，库存恒定跨越空窗",
            })
    empty_crossings.sort(key=lambda item: (-item["empty_moments"], item["node"]))

    # ---- 密集计划的逐时刻库存台账 ----
    inventory_timeline = None
    if plan.deadline <= 24:
        timeline = {}
        for node in plan.nodes:
            if node == plan.sink:
                continue
            per_time = []
            for t in range(plan.deadline + 1):
                stock = 0
                for seg in segments:
                    if seg["node"] == node and seg["from"] <= t < seg["to"]:
                        stock = seg["amount"]
                        break
                per_time.append({"time": t, "stock": stock})
            timeline[node] = per_time
        inventory_timeline = timeline

    # ---- 最优性割证据 ----
    cut_items = []
    cut_capacity = 0
    for arc in network.arcs:
        fr_reach = network.index[arc.fr_label] in reachable_idx
        to_reach = network.index[arc.to_label] in reachable_idx
        if fr_reach and not to_reach:
            cut_capacity += arc.cap
            item = dict(arc.descriptor)
            item["network_capacity"] = arc.cap
            item["flow"] = arc.flow()
            cut_items.append(item)
    if cut_capacity != value:
        raise RuntimeError(
            f"内部一致性错误：残量割容量 {cut_capacity} 与最大流 {value} 不一致")

    source_side = sorted(reachable_labels, key=_label_sort_key)
    profile = "dense" if plan.deadline <= 24 else "sparse"

    report = {
        "format": CERT_FORMAT,
        "plan": plan.document(),
        "plan_id": plan.plan_id(),
        "profile": profile,
        "deadline": plan.deadline,
        "supply": plan.supply,
        "nonzero_shifts": plan.nonzero_shift_count(),
        "delivered": value,
        "optimal": True,
        "flow_schedule": flow_schedule,
        "shifts": sorted(shift_rows, key=lambda r: (r["edge"], r["departure"])),
        "deliveries_by_time": {k: deliveries_by_time[k]
                               for k in sorted(deliveries_by_time, key=int)},
        "inventory_segments": sorted(positive_segments,
                                     key=lambda s: (s["node"], s["from"], s["to"])),
        "inventory_intervals": intervals,
        "inventory_timeline": inventory_timeline,
        "empty_window_crossings": empty_crossings,
        "deadline_arrivals": sorted(deadline_rows, key=lambda r: (r["edge"], r["departure"])),
        "outside_deadline_shifts": outside,
        "ignored_sink_departures": ignored_sink,
        "proof": {
            "method": "离散时间展开整数最大流 + 残量可达最小割（Dinic）",
            "expanded_nodes": len(network.labels),
            "expanded_arcs": len(network.arcs),
            "value": value,
            "cut_capacity": cut_capacity,
            "source_side": source_side,
            "cut": cut_items,
            "criterion": "送达流值等于源侧割容量，由最大流最小割定理证明总送达最优",
        },
    }
    report["certificate_id"] = digest(report)
    return report


def _label_sort_key(label):
    if label in (S_LABEL, K_LABEL):
        return (0, label)
    node, _, time = label.rpartition("#")
    return (1, node, int(time))
