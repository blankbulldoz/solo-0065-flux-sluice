from ..graph.errors import MissingError
from .arc import Arc
from .replay import prefix


def probe(graph, result, index, edge_id):
    edge = next((edge for edge in graph.edges if edge.id == edge_id), None)
    if edge is None:
        raise MissingError(f"不存在边 {edge_id}")
    _, flow = prefix(graph, result, index)
    return {"index": index, "edge": edge.id, "flow": flow[edge.id], "capacity": edge.capacity,
            "arcs": [Arc(edge, d).describe() | {"remaining": Arc(edge, d).remaining(flow)} for d in (1, -1)]}
