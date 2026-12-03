from ..graph.errors import InputError
from ..graph.fields import identifier


def cut(graph, source_side):
    if not isinstance(source_side, (list, tuple)):
        raise InputError("源侧须为节点列表")
    side = {identifier(node, "割节点") for node in source_side}
    if (len(side) != len(source_side) or not side <= set(graph.nodes)
            or graph.source not in side or graph.sink in side):
        raise InputError("源侧须包含源点、排除汇点且只含不重复的图内节点")
    outgoing = [edge for edge in graph.edges if edge.tail in side and edge.head not in side]
    incoming = [edge.id for edge in graph.edges if edge.head in side and edge.tail not in side]
    return {"source_side": sorted(side), "outgoing": [edge.id for edge in outgoing],
            "incoming": incoming, "capacity": sum(edge.capacity for edge in outgoing)}
