from ..graph.errors import InputError
from ..graph.fields import MAX_CAPACITY, fields, identifier, integer


def normalize_commitments(graph, data):
    """把逐边最低承诺归一化为覆盖全部原边身份的字典，缺省边为零下限。"""
    if not isinstance(data, list):
        raise InputError("最低承诺须为列表，每项含 edge 与 minimum")
    if len(data) > len(graph.edges):
        raise InputError("最低承诺数量不能超过原图边数")
    known = {edge.id for edge in graph.edges}
    chosen = {}
    for item in data:
        fields(item, "edge minimum", "最低承诺")
        edge_id = identifier(item["edge"], "承诺边")
        if edge_id not in known:
            raise InputError(f"承诺边 {edge_id} 不在图中")
        if edge_id in chosen:
            raise InputError(f"边 {edge_id} 的最低承诺重复")
        chosen[edge_id] = integer(item["minimum"], 0, MAX_CAPACITY, f"边 {edge_id} 的最低承诺")
    bounds = {edge.id: chosen.get(edge.id, 0) for edge in graph.edges}
    for edge in graph.edges:
        if bounds[edge.id] > edge.capacity:
            raise InputError(f"边 {edge.id} 的最低承诺 {bounds[edge.id]} 超过容量 {edge.capacity}")
    return bounds


def describe_bounds(graph, bounds):
    return [{"edge": edge.id, "minimum": bounds[edge.id], "capacity": edge.capacity}
            for edge in graph.edges]
