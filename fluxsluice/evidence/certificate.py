from ..graph.compile import compile_graph
from ..graph.errors import InputError
from ..graph.fields import fields, integer
from ..graph.identity import graph_id
from .balance import conserved_value
from .cuts import cut
from .handoff import FORMAT as HANDOFF_FORMAT
from .handoff import verify as verify_handoff

FORMAT = "fluxsluice-optimum/1"


def issue(graph, solution):
    return {"format": FORMAT, "graph": graph.document(), "graph_id": graph_id(graph),
            "value": solution.value, "flow": solution.flow, "source_side": list(solution.source_side)}


def verify(document):
    fields(document, "format graph graph_id value flow source_side", "证书")
    if document["format"] != FORMAT:
        raise InputError("证书格式未知")
    graph = compile_graph(document["graph"])
    if graph_id(graph) != document["graph_id"]:
        raise InputError("原图内容与证书图地址不一致")
    value = integer(document["value"], 0, sum(e.capacity for e in graph.edges), "声明输送量")
    lower = conserved_value(graph, document["flow"])
    upper = cut(graph, document["source_side"])
    if value != lower or value != upper["capacity"]:
        raise InputError(f"声明值 {value}、流量 {lower} 与割容量 {upper['capacity']} 须相等")
    return graph, value, upper


def verify_document(document):
    if not isinstance(document, dict) or "format" not in document:
        return verify(document)
    if document["format"] == HANDOFF_FORMAT:
        return verify_handoff(document)
    if document["format"].startswith("fluxsluice-handoff/"):
        raise InputError("交接证据格式版本未知")
    graph, value, upper = verify(document)
    return {"graph": graph, "value": value, "cut": upper, "lower": value,
            "upper": upper, "closed": True}
