from dataclasses import replace

from .errors import InputError
from .fields import MAX_CAPACITY, fields, identifier, integer


def revised(graph, edits):
    if not isinstance(edits, list) or len(edits) > len(graph.edges):
        raise InputError("容量编辑须为列表，数量不能超过原图边数")
    capacities = {}
    edge_ids = {e.id for e in graph.edges}
    for item in edits:
        fields(item, "edge capacity", "容量编辑")
        key = identifier(item["edge"], "边")
        if key not in edge_ids or key in capacities:
            raise InputError(f"编辑中的边 {key} 未知或重复")
        capacities[key] = integer(item["capacity"], 0, MAX_CAPACITY, "边容量")
    return replace(graph, edges=tuple(replace(e, capacity=capacities.get(e.id, e.capacity))
                                     for e in graph.edges))
