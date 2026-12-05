from ..engine.arc import Arc
from ..graph.compile import compile_graph
from ..graph.errors import InputError
from ..graph.fields import fields, integer
from ..graph.identity import graph_id
from .balance import conserved_value
from .cuts import cut

FORMAT = "fluxsluice-handoff/1"


def issue(graph, result, breakpoint_index, source_side):
    integer(breakpoint_index, 0, len(result.steps), "断点步数")
    residual_flow = {edge.id: 0 for edge in graph.edges}
    value = 0
    for step in result.steps[:breakpoint_index]:
        for arc in step.path:
            residual_flow[arc.edge.id] += arc.direction * step.units
        value += step.units
    bound = cut(graph, source_side)
    return {
        "format": FORMAT,
        "graph": graph.document(),
        "graph_id": graph_id(graph),
        "breakpoint": breakpoint_index,
        "steps": [
            {"units": step.units,
             "path": [{"edge": arc.edge.id, "direction": arc.direction} for arc in step.path]}
            for step in result.steps[:breakpoint_index]
        ],
        "flow": residual_flow,
        "source_side": bound["source_side"],
        "lower": value,
        "upper": bound["capacity"],
    }


def _arc(graph, entry):
    fields(entry, "edge direction", "回放弧")
    edge = next((item for item in graph.edges if item.id == entry["edge"]), None)
    if edge is None:
        raise InputError(f"回放弧引用了图中不存在的边 {entry['edge']}")
    direction = entry["direction"]
    if type(direction) is not int or direction not in (1, -1):
        raise InputError("回放弧方向须为 1 或 -1")
    return Arc(edge, direction)


def verify(document):
    fields(document, "format graph graph_id breakpoint steps flow source_side lower upper", "交接证据")
    if document["format"] != FORMAT:
        raise InputError("交接证据格式未知")
    graph = compile_graph(document["graph"])
    if graph_id(graph) != document["graph_id"]:
        raise InputError("原图内容与证据图地址不一致")
    max_steps = sum(edge.capacity for edge in graph.edges)
    breakpoint_index = integer(document["breakpoint"], 0, max_steps, "断点步数")
    raw_steps = document["steps"]
    if not isinstance(raw_steps, list) or len(raw_steps) != breakpoint_index:
        raise InputError("断点步数须与已回放增广步数量一致")

    edges_by_id = {edge.id: edge for edge in graph.edges}
    replayed = {edge.id: 0 for edge in graph.edges}
    replayed_value = 0
    for position, raw_step in enumerate(raw_steps, start=1):
        fields(raw_step, "units path", f"第 {position} 步")
        path = [_arc(graph, entry) for entry in raw_step["path"]]
        if not path:
            raise InputError(f"第 {position} 步的增广路不能为空")
        source, sink = graph.source, graph.sink
        if path[0].tail != source or path[-1].head != sink:
            raise InputError(f"第 {position} 步的增广路须从源点到汇点")
        if any(path[index].head != path[index + 1].tail for index in range(len(path) - 1)):
            raise InputError(f"第 {position} 步的增广路节点不连续")
        units = integer(raw_step["units"], 1, 1_000_000, f"第 {position} 步增广量")
        for arc in path:
            edge = edges_by_id[arc.edge.id]
            used = replayed[arc.edge.id]
            remaining = edge.capacity - used if arc.direction == 1 else used
            if remaining < units:
                raise InputError(f"第 {position} 步在边 {arc.edge.id} 上的残量不足")
        for arc in path:
            replayed[arc.edge.id] += arc.direction * units
        replayed_value += units

    lower = conserved_value(graph, document["flow"])
    if document["flow"] != replayed:
        raise InputError("断点逐边流与所声明回放前缀重放结果不一致")
    upper = cut(graph, document["source_side"])

    declared_lower = integer(document["lower"], 0,
                             sum(edge.capacity for edge in graph.edges), "声明下界")
    declared_upper = integer(document["upper"], 0,
                             sum(edge.capacity for edge in graph.edges), "声明上界")
    if declared_lower != replayed_value or declared_lower != lower:
        raise InputError("声明下界与回放净送达量或可行流净值不一致")
    if declared_upper != upper["capacity"]:
        raise InputError("声明上界与候选割容量不一致")
    if lower > upper["capacity"]:
        raise InputError("可行流下界不得超过候选割上界")
    return {
        "graph": graph,
        "breakpoint": breakpoint_index,
        "flow": document["flow"],
        "lower": lower,
        "upper": upper,
        "closed": lower == upper["capacity"],
    }
