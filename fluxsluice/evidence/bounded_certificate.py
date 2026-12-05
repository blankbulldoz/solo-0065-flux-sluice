from ..graph.compile import compile_graph
from ..graph.errors import InputError
from ..graph.fields import fields, identifier, integer
from ..graph.identity import graph_id
from .bounded import bounded_balance, bounded_cut, verify_conflict

BOUNDED_FORMAT = "fluxsluice-bounded/1"
CONFLICT_FORMAT = "fluxsluice-bounded-conflict/1"
_BASE_KEYS = "format graph graph_id commitments"


def _document(bounds, graph):
    return {"commitments": [{"edge": edge.id, "minimum": bounds[edge.id]}
                            for edge in graph.edges if bounds[edge.id]]}


def issue_bounded(graph, solution):
    """签发带最低承诺的交接证书：可行给最优流与夹紧割，不可行给冲突见证。"""
    if solution.feasible:
        return {"format": BOUNDED_FORMAT, "graph": graph.document(),
                "graph_id": graph_id(graph), **_document(solution.bounds, graph),
                "value": solution.value, "flow": solution.flow,
                "source_side": list(solution.source_side)}
    conflict = solution.conflict
    return {"format": CONFLICT_FORMAT, "graph": graph.document(),
            "graph_id": graph_id(graph), **_document(solution.bounds, graph),
            "witness_nodes": list(conflict.witness_nodes)}


def _load(document, extra_keys):
    fields(document, f"{_BASE_KEYS} {extra_keys}".strip(), "承诺证书")
    graph = compile_graph(document["graph"])
    if graph_id(graph) != document["graph_id"]:
        raise InputError("原图内容与证书图地址不一致")
    raw = document["commitments"]
    if not isinstance(raw, list):
        raise InputError("最低承诺须为列表")
    chosen = {}
    for item in raw:
        fields(item, "edge minimum", "最低承诺")
        edge_id = identifier(item["edge"], "承诺边")
        edge = next((edge for edge in graph.edges if edge.id == edge_id), None)
        if edge is None:
            raise InputError(f"承诺边 {edge_id} 不在图中")
        if edge_id in chosen:
            raise InputError(f"边 {edge_id} 的最低承诺重复")
        chosen[edge_id] = integer(item["minimum"], 0, edge.capacity,
                                  f"边 {edge_id} 的最低承诺")
    bounds = {edge.id: chosen.get(edge.id, 0) for edge in graph.edges}
    return graph, bounds


def verify_bounded(document):
    if not isinstance(document, dict) or document.get("format") not in (
            BOUNDED_FORMAT, CONFLICT_FORMAT):
        raise InputError("证书格式未知")
    if document["format"] == BOUNDED_FORMAT:
        graph, bounds = _load(document, "value flow source_side")
        ceiling = sum(edge.capacity for edge in graph.edges)
        value = integer(document["value"], 0, ceiling, "声明净输送量")
        flow_value = bounded_balance(graph, bounds, document["flow"])
        bound = bounded_cut(graph, bounds, document["source_side"])
        if value != flow_value or value != bound["capacity"]:
            raise InputError(
                f"声明值 {value}、净输送 {flow_value} 与承诺割上界 {bound['capacity']} 须相等")
        return graph, bounds, {"valid": True, "feasible": True, "value": value,
                               "flow": document["flow"], "cut": bound}
    graph, bounds = _load(document, "witness_nodes")
    bound = verify_conflict(graph, bounds, document["witness_nodes"])
    return graph, bounds, {"valid": True, "feasible": False, "conflict": bound}
