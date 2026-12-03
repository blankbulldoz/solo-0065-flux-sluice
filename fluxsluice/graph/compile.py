from .errors import InputError
from .fields import MAX_CAPACITY, fields, identifier, integer
from .model import Edge, Graph


def compile_graph(data):
    fields(data, "name source sink nodes edges", "容量图")
    name = data["name"]
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
        raise InputError("图名须含 1 至 80 个字符")
    raw_nodes = data["nodes"]
    if not isinstance(raw_nodes, list) or not 2 <= len(raw_nodes) <= 48:
        raise InputError("节点数须为 2 至 48")
    nodes = {identifier(item, "节点") for item in raw_nodes}
    if len(nodes) != len(raw_nodes):
        raise InputError("节点标识重复")
    source = identifier(data["source"], "源点")
    sink = identifier(data["sink"], "汇点")
    if source == sink or not {source, sink} <= nodes:
        raise InputError("源点与汇点须不同并存在于图中")
    raw_edges = data["edges"]
    if not isinstance(raw_edges, list) or len(raw_edges) > 180:
        raise InputError("边须为列表，最多 180 条")
    edges = {}
    for raw in raw_edges:
        fields(raw, "id tail head capacity", "有向边")
        edge_id = identifier(raw["id"], "边")
        tail = identifier(raw["tail"], "起点")
        head = identifier(raw["head"], "终点")
        if edge_id in edges or tail == head or not {tail, head} <= nodes:
            raise InputError(f"边 {edge_id} 标识重复、端点未知或形成自环")
        edges[edge_id] = Edge(edge_id, tail, head,
                              integer(raw["capacity"], 0, MAX_CAPACITY, "边容量"))
    return Graph(name.strip(), source, sink, tuple(sorted(nodes)), tuple(edges[k] for k in sorted(edges)))
