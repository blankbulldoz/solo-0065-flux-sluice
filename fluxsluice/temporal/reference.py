"""独立参照求解器，仅供验收交叉核对，不参与工作台主链路。

包含三条与主求解器不同的核对路径：

- :func:`edmonds_karp_value`：在任意展开弧表上用 BFS 增广（Edmonds–Karp），
  与主链路的 Dinic 实现相互独立；
- :func:`dense_grid_value`：在 ``0..deadline`` 全整数时刻网格上建网求解，
  用来证明事件压缩不改变最优值；
- :func:`bruteforce_optimum`：对极小实例枚举每个班次的整数流量，按时刻递推
  库存与上限，直接求最大汇点到达——不经过任何流网络定理。
"""

from collections import deque
from itertools import product

from .model import INF_CAP
from .network import K_LABEL, S_LABEL, build_expanded


def edmonds_karp_value(plan, dense=False):
    network = build_expanded(plan, dense=dense)
    n = len(network.labels)
    graph = [[] for _ in range(n)]  # 每条为 [to, rev, cap]

    def add(fr, to, cap):
        fwd = [to, len(graph[to]), cap]
        rev = [fr, len(graph[fr]), 0]
        graph[fr].append(fwd)
        graph[to].append(rev)
        return fwd

    for arc in network.arcs:
        add(network.index[arc.fr_label], network.index[arc.to_label], arc.cap)

    source, sink = network.s, network.k
    total = 0
    while True:
        parent_node = [-1] * n
        parent_edge = [None] * n
        parent_node[source] = source
        queue = deque([source])
        while queue and parent_node[sink] < 0:
            v = queue.popleft()
            for edge in graph[v]:
                to, _rev, residual = edge
                if residual > 0 and parent_node[to] < 0:
                    parent_node[to] = v
                    parent_edge[to] = edge
                    queue.append(to)
        if parent_node[sink] < 0:
            return total
        pushed = 10**30
        v = sink
        while v != source:
            edge = parent_edge[v]
            pushed = min(pushed, edge[2])
            v = parent_node[v]
        v = sink
        while v != source:
            edge = parent_edge[v]
            edge[2] -= pushed
            graph[v][edge[1]][2] += pushed
            v = parent_node[v]
        total += pushed


def dense_grid_value(plan):
    return edmonds_karp_value(plan, dense=True)


def bruteforce_optimum(plan):
    """枚举所有可用班次流量，返回 (最优送达, 一组最优流量字典)。

    仅适用于班次少、容量小的实例（调用方负责控制组合数）。
    """
    variables = []  # (edge_id, time, cap, arrival, head)
    for edge in plan.edges:
        if edge.tail == plan.sink:
            continue
        for shift in edge.shifts:
            arrival = edge.arrival(shift)
            if arrival > plan.deadline:
                continue
            variables.append((edge.id, shift.time, shift.capacity, arrival, edge.head))

    best = -1
    best_choice = None
    ranges = [range(cap + 1) for _e, _t, cap, _a, _h in variables]
    for choice in product(*ranges):
        departures = {}   # (node, time) -> units
        arrivals = {}
        for (eid, t, cap, arrival, head), x in zip(variables, choice):
            if x == 0:
                continue
            # 找到该班次的 tail
            edge = next(e for e in plan.edges if e.id == eid)
            departures[(edge.tail, t)] = departures.get((edge.tail, t), 0) + x
            arrivals[(head, arrival)] = arrivals.get((head, arrival), 0) + x
        stock = {node: (plan.supply if node == plan.source else 0) for node in plan.nodes}
        delivered = 0
        feasible = True
        for moment in range(plan.deadline + 1):
            for node in plan.nodes:
                stock[node] += arrivals.get((node, moment), 0)
                stock[node] -= departures.get((node, moment), 0)
                if stock[node] < 0:
                    feasible = False
                    break
                cap = plan.storage_cap(node)
                if node != plan.sink and cap is not None and stock[node] > cap:
                    feasible = False
                    break
                if node == plan.sink:
                    delivered += arrivals.get((node, moment), 0)
            if not feasible:
                break
        if feasible and delivered > best:
            best = delivered
            best_choice = dict(zip([(e, t) for e, t, _c, _a, _h in variables], choice))
    return best, best_choice
