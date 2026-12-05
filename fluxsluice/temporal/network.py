"""时间展开网络的构造。

两种等价的展开方式：

- :func:`build_expanded` 按「相关时刻」压缩：只保留 0、截止时刻，以及每个可用班次的
  发运时刻（起点事件）和到达时刻（终点事件）。节点 ``(v, t)`` 之间用库存弧连接同一
  节点相邻的相关时刻，弧容量即该节点库存上限。截止时刻到 10000、全图仅 120 个
  非零班次时，展开规模仍为 O(节点数 × 班次数)。
- :func:`build_dense_grid` 在每个整数时刻 0..deadline 都建立节点，供密集计划与
  独立交叉核对使用。

两种构造给出的最大送达量完全相同：压缩只是把没有任何事件的整数区间合并成一条
库存弧，库存流量在区间内恒定。
"""

from dataclasses import dataclass, field

from .model import INF_CAP

S_LABEL = "__S__"
K_LABEL = "__K__"


def node_label(node, time):
    # '#' 不属于节点标识字符集，因此不会与终端标签冲突。
    return f"{node}#{time}"


@dataclass
class ArcRecord:
    kind: str                 # supply | inventory | shift | delivery
    cap: int                  # 原网络容量
    fr_label: str
    to_label: str
    descriptor: dict
    fwd: list | None = field(default=None, repr=False, compare=False)

    def flow(self):
        if self.fwd is None:
            return 0
        return self.cap - self.fwd[2]


@dataclass
class ExpandedNetwork:
    plan: object
    labels: list[str]
    index: dict[str, int]
    s: int
    k: int
    arcs: list[ArcRecord]
    event_times: dict[str, tuple[int, ...]]
    dense: bool = False

    def label_of(self, idx):
        return self.labels[idx]


def _label_index(labels, index, label):
    if label not in index:
        index[label] = len(labels)
        labels.append(label)
    return index[label]


def _usable_shifts(plan):
    """返回 (edge, shift, arrival) 列表；汇点作为起点的班次不进入送达网络。"""
    result = []
    for edge in plan.edges:
        for shift in edge.shifts:
            arrival = edge.arrival(shift)
            if arrival > plan.deadline:
                continue
            if edge.tail == plan.sink:
                continue
            result.append((edge, shift, arrival))
    return result


def _event_times(plan, usable, dense=False):
    if dense:
        grid = tuple(range(plan.deadline + 1))
        return {node: grid for node in plan.nodes}
    events = {node: {0, plan.deadline} for node in plan.nodes}
    for edge, shift, arrival in usable:
        events[edge.tail].add(shift.time)
        events[edge.head].add(arrival)
    return {node: tuple(sorted(times)) for node, times in events.items()}


def build_expanded(plan, dense=False):
    usable = _usable_shifts(plan)
    event_times = _event_times(plan, usable, dense=dense)

    labels = [S_LABEL, K_LABEL]
    index = {S_LABEL: 0, K_LABEL: 1}
    arcs: list[ArcRecord] = []

    def vid(node, time):
        return _label_index(labels, index, node_label(node, time))

    # 先建立全部节点-时刻编号，保证弧记录里的端点标签稳定。
    for node in plan.nodes:
        for time in event_times[node]:
            vid(node, time)

    # 1) 源点在时刻 0 的给定供给（超级源 -> source#0）。
    arcs.append(ArcRecord(
        "supply", plan.supply, S_LABEL, node_label(plan.source, 0),
        {"kind": "supply", "node": plan.source, "time": 0, "capacity": plan.supply},
    ))

    # 2) 库存弧：同一节点相邻相关时刻之间持有货物。汇点是累计终点，不设库存。
    for node in plan.nodes:
        if node == plan.sink:
            continue
        times = event_times[node]
        cap = plan.storage_cap(node)
        if cap is None:
            cap = INF_CAP
        for left, right in zip(times, times[1:]):
            arcs.append(ArcRecord(
                "inventory", cap, node_label(node, left), node_label(node, right),
                {"kind": "inventory", "node": node, "from": left, "to": right,
                 "capacity": cap if plan.storage_cap(node) is not None else None},
            ))

    # 3) 班次弧：(tail, departure) -> (head, departure + transit)。
    for edge, shift, arrival in usable:
        arcs.append(ArcRecord(
            "shift", shift.capacity,
            node_label(edge.tail, shift.time),
            node_label(edge.head, arrival),
            {"kind": "shift", "edge": edge.id, "tail": edge.tail, "head": edge.head,
             "departure": shift.time, "transit": edge.transit, "arrival": arrival,
             "capacity": shift.capacity},
        ))

    # 4) 汇点每个相关时刻的到达都累计到超级汇；恰好在 deadline 到达同样包含。
    for time in event_times[plan.sink]:
        arcs.append(ArcRecord(
            "delivery", INF_CAP, node_label(plan.sink, time), K_LABEL,
            {"kind": "delivery", "node": plan.sink, "time": time, "capacity": None},
        ))

    return ExpandedNetwork(
        plan=plan, labels=labels, index=index, s=0, k=1, arcs=arcs,
        event_times=event_times, dense=dense,
    )
