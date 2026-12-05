from dataclasses import dataclass

from .bounded_residual import BoundedResidual, augment, explore_bounded
from .bounds import describe_bounds

SUPER_SOURCE = "*super-source*"
SUPER_SINK = "*super-sink*"


@dataclass(frozen=True)
class BoundedConflict:
    witness_nodes: tuple[str, ...]
    orientation: str
    outgoing: tuple[str, ...]
    incoming: tuple[str, ...]
    outgoing_capacity: int
    incoming_minimum: int
    required: int
    supplied: int
    deficit: int


@dataclass(frozen=True)
class BoundedSolution:
    feasible: bool
    bounds: dict[str, int]
    flow: dict[str, int] | None
    value: int | None
    source_side: tuple[str, ...] | None
    conflict: BoundedConflict | None

    def summary(self, graph):
        report = {"feasible": self.feasible, "bounds": describe_bounds(graph, self.bounds)}
        if self.feasible:
            report.update({"value": self.value, "flow": self.flow,
                           "source_side": list(self.source_side)})
        else:
            conflict = self.conflict
            report["conflict"] = {
                "witness_nodes": list(conflict.witness_nodes),
                "orientation": conflict.orientation,
                "outgoing": list(conflict.outgoing),
                "incoming": list(conflict.incoming),
                "outgoing_capacity": conflict.outgoing_capacity,
                "incoming_minimum": conflict.incoming_minimum,
                "required": conflict.required,
                "supplied": conflict.supplied,
                "deficit": conflict.deficit,
                "note": "入边最低承诺之和超过出边容量之和，任何守恒流都无法兑现全部承诺"}
        return report


def _conflict(graph, residual, reached):
    # 增广终止后超源可达集 R（不含超汇）。环流量变换的最小割恒等式：
    #   入R原边下界和 - 出R原边容量和 = 总需求 - 已满足需求 > 0，
    # 这正是带下界 s-t 流的 Hoffman 冲突不等式（t->s 回流弧容量无限不进割），
    # 可由证书核验器只凭原图、承诺和见证节点独立重算。
    side = {node for node in reached if node in set(graph.nodes)}
    all_nodes = set(graph.nodes)
    if not side or side == all_nodes:
        raise RuntimeError("冲突见证集合不合法")
    contains_source = graph.source in side
    contains_sink = graph.sink in side
    orientation = ("source_side" if contains_source and not contains_sink
                   else "sink_side" if contains_sink and not contains_source
                   else "internal")
    witness = tuple(sorted(side))
    outgoing = tuple(edge.id for edge in graph.edges
                     if edge.tail in side and edge.head not in side)
    incoming = tuple(edge.id for edge in graph.edges
                     if edge.head in side and edge.tail not in side)
    outgoing_capacity = sum(edge.capacity for edge in graph.edges if edge.id in outgoing)
    incoming_minimum = sum(residual.bounds[edge.id] for edge in graph.edges if edge.id in incoming)
    required = sum(arc.capacity for arc in residual.outgoing[residual.super_source])
    supplied = sum(arc.used for arc in residual.outgoing[residual.super_source])
    deficit = required - supplied
    if deficit <= 0 or incoming_minimum - outgoing_capacity != deficit:
        raise RuntimeError("不可行见证的缺口与割不等式不一致")
    return BoundedConflict(witness, orientation, outgoing, incoming, outgoing_capacity,
                           incoming_minimum, required, supplied, deficit)


def bounded_solve(graph, bounds):
    residual = BoundedResidual(graph, bounds, SUPER_SOURCE, SUPER_SINK)

    # 阶段一：含 t->s 回流弧的超源到超汇最大流，辅助弧全饱和当且仅当承诺可行。
    shipped, reached = augment(residual, SUPER_SOURCE, SUPER_SINK)
    if shipped != residual.required:
        if SUPER_SINK in reached:
            raise RuntimeError("超汇仍可达时增广不应终止")
        return BoundedSolution(False, bounds, None, None, None,
                               _conflict(graph, residual, reached))

    # 阶段二：拆除辅助弧与回流弧，按阶段一可行流重建原边残量后求最大流。
    seed = residual.edge_flows()
    residual.rebuild_original(seed)
    augment(residual, graph.source, graph.sink)
    flow = residual.edge_flows()
    value = residual.net_value()

    # 最优割：原边残量上从源点的可达集
    parents = explore_bounded(residual, graph.source)
    source_side = tuple(sorted(node for node in parents if node in set(graph.nodes)))
    if graph.sink in source_side:
        raise RuntimeError("最大化终局汇点不应在源侧残量可达集中")
    return BoundedSolution(True, bounds, flow, value, source_side, None)
