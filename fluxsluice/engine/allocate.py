"""多接收端整数分配。

先判定各端保底能否同时满足；可行时在保底之上最大化总送达；
总量并列的方案之间，按各端保底以上实收占保底以上需求的比例升序排列，
取字典序最大的那列比例（保底等于上限的端不参与比例）。
比例仍并列的多个最优方案按节点与边标识顺序确定性地选定一个。
"""
from fractions import Fraction
from math import ceil, floor

from ..graph.model import Edge, Graph
from .residual import Residual
from .search import explore, path_to

POOL = "@pool"  # 超级汇点：标识符规则之外的保留名，不会与图内节点冲突


def _edge_id(node):
    return f"@recv:{node}"


def _extended(graph, receivers, caps):
    """原图叠加超级汇点，各接收端按 caps 给出的容量连边。"""
    edges = list(graph.edges)
    for r in receivers:
        edges.append(Edge(_edge_id(r.node), r.node, POOL, caps[r.node]))
    nodes = tuple(sorted((*graph.nodes, POOL)))
    return Graph(graph.name, graph.source, POOL, nodes, tuple(edges))


def _maxflow(graph, initial=None, limit=None):
    """确定顺序的整数最大流；可携带初始流，并在送达 limit 时停手。"""
    residual = Residual(graph)
    if initial:
        residual.flow.update(initial)
    value = 0
    for edge in graph.edges:
        if edge.head == graph.sink:
            value += residual.flow[edge.id]
        elif edge.tail == graph.sink:
            value -= residual.flow[edge.id]
    while limit is None or value < limit:
        parents = explore(residual, graph.source, graph.sink)
        path = path_to(parents, graph.sink)
        if not path:
            break
        units = min(arc.remaining(residual.flow) for arc in path)
        if limit is not None:
            units = min(units, limit - value)
        residual.push(path, units)
        value += units
    side = explore(residual, graph.source)
    return value, residual.flow, tuple(sorted(side))


def _feasible_flow(graph, receivers, floors, caps, total):
    """逐端送达不低于 floors、总量恰为 total 的整数流；不存在时返回 None。"""
    base = sum(floors.values())
    if base > total or any(floors[r.node] > caps[r.node] for r in receivers):
        return None
    value, flow, _ = _maxflow(_extended(graph, receivers, floors), limit=base)
    if value < base:
        return None
    if base == total:
        return flow
    value, flow, _ = _maxflow(_extended(graph, receivers, caps), initial=flow, limit=total)
    return flow if value >= total else None


def _attempt(graph, receivers, fixed, floors_open, caps_closed, total):
    floors = {**floors_open, **fixed}
    caps = {r.node: r.limit for r in receivers}
    caps.update(fixed)
    caps.update(caps_closed)
    return _feasible_flow(graph, receivers, floors, caps, total)


def _max_min(graph, receivers, fixed, waiting, lo, total):
    """未固定端共同比例的最大下界：最大的 λ 使各端送达可达 保底+λ·需求。"""
    def floors_at(level):
        return {r.node: r.guarantee + ceil(level * r.demand) for r in waiting}

    def ok(level):
        return _attempt(graph, receivers, fixed, floors_at(level), {}, total) is not None

    hi = Fraction(2)  # 比例上界为 1，hi 必然不可行
    span = max(r.demand for r in waiting)
    for _ in range(2 * span.bit_length() + 2):
        mid = (lo + hi) / 2
        if ok(mid):
            lo = mid
        else:
            hi = mid
    points = set()
    for r in waiting:
        for k in (ceil(lo * r.demand), ceil(lo * r.demand) + 1):
            point = Fraction(k, r.demand)
            if lo <= point < hi:
                points.add(point)
    for point in sorted(points, reverse=True):
        if ok(point):
            return point
    raise RuntimeError("最大最小比例定位失败")


def _can_exceed(graph, receivers, fixed, base, target, level, total):
    """其余端守住 level 时，target 的比例能否严格超过 level。"""
    bump = target.guarantee + floor(level * target.demand) + 1
    if bump > target.limit:
        return False
    floors = dict(base)
    floors[target.node] = bump
    return _attempt(graph, receivers, fixed, floors, {}, total) is not None


def _integer(level, receiver):
    gain = level * receiver.demand
    if gain.denominator != 1:
        raise RuntimeError("被锁定端的比例须落在整数送达上")
    return int(gain)


def _pin_candidate(graph, receivers, fixed, base, waiting, level, total):
    """比例并列时，找出可以钉在当前比例上的接收端（按节点标识顺序）。"""
    for r in waiting:
        gain = level * r.demand
        if gain.denominator != 1:
            continue
        floors = dict(base)
        floors[r.node] = r.guarantee + int(gain)
        if _attempt(graph, receivers, fixed, floors, {r.node: floors[r.node]}, total) is not None:
            return r.node, floors[r.node]
    raise RuntimeError("比例并列时未能钉住任何接收端")


def _find_move(graph, receivers, delivered, total):
    """寻找一次让比例列严格变好的单位转移；不存在时返回 None。"""
    open_ = [r for r in receivers if r.demand > 0]
    for lose in open_:
        if delivered[lose.node] <= lose.guarantee:
            continue
        rho_lose = Fraction(delivered[lose.node] - lose.guarantee, lose.demand)
        for gain in open_:
            if gain.node == lose.node or delivered[gain.node] >= gain.limit:
                continue
            rho_gain = Fraction(delivered[gain.node] - gain.guarantee, gain.demand)
            before = sorted((rho_gain, rho_lose))
            after = sorted((rho_gain + Fraction(1, gain.demand),
                            rho_lose - Fraction(1, lose.demand)))
            if after <= before:
                continue
            trial = dict(delivered)
            trial[gain.node] += 1
            trial[lose.node] -= 1
            if _feasible_flow(graph, receivers, trial, trial, sum(trial.values())) is not None:
                return gain.node, lose.node
    return None


def _polish(graph, receivers, delivered, total):
    """并列选定后做单位转移核验；理论上零轮，保证比例列精确字典序最优。"""
    delivered = dict(delivered)
    for _ in range(10_000):
        move = _find_move(graph, receivers, delivered, total)
        if move is None:
            return delivered
        gain, lose = move
        delivered[gain] += 1
        delivered[lose] -= 1
    raise RuntimeError("比例修正未收敛")


def _fair_deliveries(graph, receivers, total):
    fixed = {r.node: r.guarantee for r in receivers if r.demand == 0}
    waiting = [r for r in receivers if r.demand > 0]
    level = Fraction(0)
    tied = False
    while waiting:
        level = _max_min(graph, receivers, fixed, waiting, level, total)
        base = {r.node: r.guarantee + ceil(level * r.demand) for r in waiting}
        locked = [r for r in waiting
                  if not _can_exceed(graph, receivers, fixed, base, r, level, total)]
        if locked:
            for r in locked:
                fixed[r.node] = r.guarantee + _integer(level, r)
        else:
            tied = True
            node, value = _pin_candidate(graph, receivers, fixed, base, waiting, level, total)
            fixed[node] = value
        waiting = [r for r in waiting if r.node not in fixed]
    if tied:
        fixed = _polish(graph, receivers, fixed, total)
    return fixed


def _infeasible(graph, receivers, joint_max, side, guarantees_total):
    solo = {}
    for r in receivers:
        solo[r.node], _, _ = _maxflow(_extended(graph, [r], {r.node: r.limit}))
    capacity = sum(edge.capacity for edge in graph.edges
                   if edge.tail in side and edge.head not in side)
    capacity += sum(r.guarantee for r in receivers if r.node in side)
    return {
        "status": "infeasible",
        "guarantees_total": guarantees_total,
        "joint_max": joint_max,
        "deficit": guarantees_total - joint_max,
        "unreachable": [r.node for r in receivers if solo[r.node] < r.guarantee],
        "bottleneck": {
            "source_side": [node for node in side if node != POOL],
            "capacity": capacity,
            "receivers_beyond": [r.node for r in receivers if r.node not in side],
        },
        "receivers": [{"node": r.node, "guarantee": r.guarantee, "limit": r.limit,
                       "solo_max": solo[r.node]} for r in receivers],
    }


def _ok(graph, receivers, delivered, flow, total, guarantees_total):
    rows = []
    for r in receivers:
        ratio = None
        if r.demand:
            gain = Fraction(delivered[r.node] - r.guarantee, r.demand)
            ratio = [gain.numerator, gain.denominator]
        rows.append({"node": r.node, "guarantee": r.guarantee, "limit": r.limit,
                     "delivered": delivered[r.node], "ratio": ratio})
    ladder = sorted((row for row in rows if row["ratio"] is not None),
                    key=lambda row: (Fraction(*row["ratio"]), row["node"]))
    return {
        "status": "ok",
        "total": total,
        "guarantees_total": guarantees_total,
        "receivers": rows,
        "ladder": [{"node": row["node"], "ratio": row["ratio"]} for row in ladder],
        "flow": {edge.id: flow[edge.id] for edge in graph.edges},
    }


def allocate(graph, receivers):
    floors = {r.node: r.guarantee for r in receivers}
    caps = {r.node: r.limit for r in receivers}
    guarantees_total = sum(floors.values())
    joint = _extended(graph, receivers, floors)
    value, flow, side = _maxflow(joint, limit=guarantees_total)
    if value < guarantees_total:
        return _infeasible(graph, receivers, value, side, guarantees_total)
    total, _, _ = _maxflow(_extended(graph, receivers, caps), initial=flow)
    delivered = _fair_deliveries(graph, receivers, total)
    flow = _feasible_flow(graph, receivers, delivered, delivered, total)
    if flow is None:
        raise RuntimeError("公平分配无法落成逐边流")
    return _ok(graph, receivers, delivered, flow, total, guarantees_total)
