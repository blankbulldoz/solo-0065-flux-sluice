from ..graph.errors import InputError
from ..graph.fields import integer


def conserved_value(graph, flow):
    if not isinstance(flow, dict) or set(flow) != {edge.id for edge in graph.edges}:
        raise InputError("逐边流量须覆盖完整的原边标识集")
    balance = dict.fromkeys(graph.nodes, 0)
    for edge in graph.edges:
        value = integer(flow[edge.id], 0, edge.capacity, f"边 {edge.id} 的流量")
        balance[edge.tail] -= value
        balance[edge.head] += value
    invalid = [v for v in graph.nodes if v not in (graph.source, graph.sink) and balance[v]]
    if invalid:
        raise InputError(f"节点 {invalid[0]} 的流量不守恒")
    value = balance[graph.sink]
    if value < 0 or value != -balance[graph.source]:
        raise InputError("源汇的净送达量无效")
    return value
