from ..graph.errors import InputError
from ..graph.fields import integer


def bounded_balance(graph, bounds, flow):
    """独立核验逐边流落在 [最低承诺, 容量] 内且内部节点守恒，返回净输送量。"""
    if not isinstance(flow, dict) or set(flow) != {edge.id for edge in graph.edges}:
        raise InputError("逐边流量须覆盖完整的原边标识集")
    balance = dict.fromkeys(graph.nodes, 0)
    for edge in graph.edges:
        low = bounds[edge.id]
        value = integer(flow[edge.id], low, edge.capacity, f"边 {edge.id} 的流量")
        balance[edge.tail] -= value
        balance[edge.head] += value
    invalid = [node for node in graph.nodes
               if node not in (graph.source, graph.sink) and balance[node]]
    if invalid:
        raise InputError(f"节点 {invalid[0]} 的流量不守恒")
    value = balance[graph.sink]
    if value < 0 or value != -balance[graph.source]:
        raise InputError("源汇的净送达量无效")
    return value


def bounded_cut(graph, bounds, source_side):
    """带下界的 s-t 割：出边容量和减入边最低承诺和，即任何可行流的净上界。"""
    if not isinstance(source_side, (list, tuple)):
        raise InputError("源侧须为节点列表")
    side = set(source_side)
    if (len(side) != len(source_side) or not side <= set(graph.nodes)
            or graph.source not in side or graph.sink in side):
        raise InputError("源侧须包含源点、排除汇点且只含不重复的图内节点")
    outgoing = [edge for edge in graph.edges if edge.tail in side and edge.head not in side]
    incoming = [edge for edge in graph.edges if edge.head in side and edge.tail not in side]
    capacity = sum(edge.capacity for edge in outgoing) - sum(bounds[edge.id] for edge in incoming)
    return {"source_side": sorted(side),
            "outgoing": [edge.id for edge in outgoing],
            "incoming": [edge.id for edge in incoming],
            "outgoing_capacity": sum(edge.capacity for edge in outgoing),
            "incoming_minimum": sum(bounds[edge.id] for edge in incoming),
            "capacity": capacity}


def verify_conflict(graph, bounds, witness_nodes):
    """独立核验不可行见证：见证集的入边最低承诺和严格大于出边容量和。

    带下界 s-t 流（含 t->s 无限回流弧的环流量形式）的 Hoffman 可行判据：
    对每个非空真子集 X，入 X 原边的下界和不得超过出 X 原边的容量和。
    违反该不等式即证明承诺整体不可行——即使每条边自身的上下界都合法。
    见证集可以只含内部节点（局部守恒缺口），也可以含源或汇（割方向缺口）。
    """
    if not isinstance(witness_nodes, (list, tuple)):
        raise InputError("不可行见证须为节点列表")
    side = set(witness_nodes)
    all_nodes = set(graph.nodes)
    if (len(side) != len(witness_nodes) or not side <= all_nodes
            or not side or side == all_nodes):
        raise InputError("见证集须是非空、无重复且不等于全图的节点集合")
    contains_source = graph.source in side
    contains_sink = graph.sink in side
    orientation = ("source_side" if contains_source and not contains_sink
                   else "sink_side" if contains_sink and not contains_source
                   else "internal")
    outgoing = [edge for edge in graph.edges if edge.tail in side and edge.head not in side]
    incoming = [edge for edge in graph.edges if edge.head in side and edge.tail not in side]
    outgoing_capacity = sum(edge.capacity for edge in outgoing)
    incoming_minimum = sum(bounds[edge.id] for edge in incoming)
    deficit = incoming_minimum - outgoing_capacity
    if deficit <= 0:
        raise InputError(
            f"见证不成立：入边最低承诺和 {incoming_minimum} 未超过出边容量和 {outgoing_capacity}")
    return {"witness_nodes": sorted(side),
            "orientation": orientation,
            "outgoing": [edge.id for edge in outgoing],
            "incoming": [edge.id for edge in incoming],
            "outgoing_capacity": outgoing_capacity,
            "incoming_minimum": incoming_minimum,
            "deficit": deficit,
            "capacity": outgoing_capacity - incoming_minimum}
