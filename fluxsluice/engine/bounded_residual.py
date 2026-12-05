from collections import deque


class _Arc:
    __slots__ = ("tail", "head", "capacity", "used", "reverse", "ref", "kind")

    def __init__(self, tail, head, capacity, ref, kind):
        self.tail = tail
        self.head = head
        self.capacity = capacity
        self.used = 0  # 净累计用量，可因反向撤流变负
        self.reverse = None
        self.ref = ref  # 原边为 (edge_id, 1)，辅助边和回流弧为 None
        self.kind = kind  # "original" | "aux" | "return"

    @property
    def residual(self):
        return self.capacity - self.used


class BoundedResidual:
    """上下界变换后的整数残量网（两阶段）。

    阶段一：用 t->s 无限回流弧把带下界 s-t 流归约为带下界环流，再叠加超源
    super_source、超汇 super_sink 的辅助弧检验可行性。原边 (l, c) 以容量
    c-l 的内部正向弧表示，配对反向弧初始容量为零。
    阶段二：可行性确认后，按阶段一可行流重建只含原边两向弧的残量网求最大流。
    不变量：每对弧用量互为相反数；原边最终流 = 自身下限 + 正向弧用量，
    撤流时用量下降但不会低于零——原边流只可撤回到自身下限。
    """

    def __init__(self, graph, bounds, super_source, super_sink):
        self.graph = graph
        self.bounds = bounds
        self.super_source = super_source
        self.super_sink = super_sink
        self.nodes = (*graph.nodes, super_source, super_sink)
        self.outgoing = {node: [] for node in self.nodes}
        self.forward = {}
        for edge in graph.edges:
            self._add(edge.tail, edge.head, edge.capacity - bounds[edge.id],
                      (edge.id, 1), "original")
        # t -> s 无限回流弧：把 s-t 流归约为环流，其用量即阶段一净输送量
        self.return_arc = self._add(
            graph.sink, graph.source,
            sum(edge.capacity for edge in graph.edges) + 1, None, "return")
        demand = dict.fromkeys(graph.nodes, 0)
        for edge in graph.edges:
            demand[edge.tail] -= bounds[edge.id]
            demand[edge.head] += bounds[edge.id]
        self.required = 0
        for node in graph.nodes:
            # demand(v) = 下界入流和 - 下界出流和。
            # demand>0：超源补弧 SS->节点；demand<0：节点补弧 节点->ST。
            if demand[node] > 0:
                self._add(super_source, node, demand[node], None, "aux")
                self.required += demand[node]
            elif demand[node] < 0:
                self._add(node, super_sink, -demand[node], None, "aux")

    def _add(self, tail, head, capacity, ref, kind):
        forward = _Arc(tail, head, capacity, ref, kind)
        backward = _Arc(head, tail, 0, None, kind)
        forward.reverse = backward
        backward.reverse = forward
        self.outgoing[tail].append(forward)
        self.outgoing[head].append(backward)
        if ref is not None and ref[1] == 1:
            self.forward[ref[0]] = forward
        return forward

    def rebuild_original(self, seed_flows):
        """阶段二：拆除辅助弧与回流弧，按阶段一可行流种入原边残量。

        种入后每张原边两向弧的残量对应该可行流还能增加或撤回的空间，
        后续增广与普通最大流完全一致；正向用量不会跌破零，撤流止于下限。
        """
        for edge in self.graph.edges:
            arc = self.forward[edge.id]
            used = seed_flows[edge.id] - self.bounds[edge.id]
            arc.used = used
            arc.reverse.used = -used
            if arc.residual < 0 or arc.reverse.residual < 0:
                raise RuntimeError("可行流种入超出原边残量区间")
        for node in self.graph.nodes:
            self.outgoing[node] = [arc for arc in self.outgoing[node]
                                   if arc.kind == "original"]
        self.outgoing[self.super_source] = []
        self.outgoing[self.super_sink] = []

    def from_node(self, node):
        return (arc for arc in self.outgoing[node] if arc.residual > 0)

    def push(self, path, units):
        for arc in path:
            arc.used += units
            arc.reverse.used -= units
            if arc.residual < 0 or arc.reverse.residual < 0:
                raise RuntimeError("残量推送超出可用余量")

    def edge_flows(self):
        return {edge.id: self.bounds[edge.id] + self.forward[edge.id].used
                for edge in self.graph.edges}

    def net_value(self):
        """完整逐边流（下界 + 内部用量）在汇点的净流入。"""
        balance = dict.fromkeys(self.graph.nodes, 0)
        for edge in self.graph.edges:
            value = self.bounds[edge.id] + self.forward[edge.id].used
            balance[edge.tail] -= value
            balance[edge.head] += value
        return balance[self.graph.sink]


def explore_bounded(residual, source, target=None):
    parents = {source: None}
    queue = deque([source])
    while queue:
        node = queue.popleft()
        for arc in residual.from_node(node):
            if arc.head in parents:
                continue
            parents[arc.head] = arc
            if arc.head == target:
                return parents
            queue.append(arc.head)
    return parents


def path_to(parents, target):
    if target not in parents:
        return ()
    reverse = []
    while (arc := parents[target]) is not None:
        reverse.append(arc)
        target = arc.tail
    return tuple(reversed(reverse))


def augment(residual, source, sink):
    """从 source 到 sink 做 BFS 增广，返回推送总量。"""
    total = 0
    while True:
        parents = explore_bounded(residual, source, sink)
        path = path_to(parents, sink)
        if not path:
            return total, tuple(sorted(parents))
        units = min(arc.residual for arc in path)
        residual.push(path, units)
        total += units
