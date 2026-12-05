from dataclasses import dataclass

from ..evidence.cuts import cut
from ..graph.errors import InputError
from ..graph.fields import fields, identifier, integer
from .arc import Arc
from .replay import prefix
from .residual import Residual
from .solve import advance
from .steps import Step

ORIGINS = ("prefix", "manual", "auto")


@dataclass(frozen=True)
class Marked:
    origin: str
    step: Step

    @property
    def units(self):
        return self.step.units

    @property
    def path(self):
        return self.step.path

    def describe(self):
        return self.step.describe() | {"origin": self.origin}


@dataclass(frozen=True)
class Branch:
    base: int
    manual: int
    source_side: tuple
    steps: tuple


def trial_arc(graph, raw):
    fields(raw, "edge direction", "试走弧")
    edge_id = identifier(raw["edge"], "试走边")
    edge = next((edge for edge in graph.edges if edge.id == edge_id), None)
    if edge is None:
        raise InputError(f"图中不存在边 {edge_id}，试走只认原边标识")
    direction = raw["direction"]
    if type(direction) is not int or direction not in (1, -1):
        raise InputError("试走方向须为 1（正向）或 -1（反向撤流）的整数")
    return Arc(edge, direction)


def trial_path(graph, raw):
    if not isinstance(raw, list) or not raw:
        raise InputError("试走路径须为非空的弧列表")
    if len(raw) > len(graph.nodes) - 1:
        raise InputError("试走路径的弧数超过简单路径上限")
    arcs = [trial_arc(graph, item) for item in raw]
    node = graph.source
    if arcs[0].tail != node:
        raise InputError(f"试走路径须从源点 {node} 出发")
    seen = {node}
    for arc in arcs:
        if arc.tail != node:
            raise InputError(f"试走弧 {arc.edge.id} 与前一段不衔接")
        node = arc.head
        if node in seen:
            raise InputError(f"试走路径重复经过节点 {node}")
        seen.add(node)
    if node != graph.sink:
        raise InputError(f"试走路径须到达汇点 {graph.sink}")
    return tuple(arcs)


def trial_step(graph, residual, raw):
    fields(raw, "path units", "试走步骤")
    path = trial_path(graph, raw["path"])
    for arc in path:
        if arc.remaining(residual.flow) < 1:
            if arc.direction == -1:
                raise InputError(f"边 {arc.edge.id} 当前没有可撤的正向流，反向撤流不合法")
            raise InputError(f"边 {arc.edge.id} 的正向剩余容量为 0")
    bottleneck = min(arc.remaining(residual.flow) for arc in path)
    units = integer(raw["units"], 1, bottleneck, "推送量")
    return Step(units, path)


def divert(graph, result, base, manual):
    integer(base, 0, len(result.steps), "分支起点")
    if not isinstance(manual, list) or len(manual) > len(graph.edges):
        raise InputError(f"试走历史须为列表，手动步数不超过 {len(graph.edges)}")
    residual = Residual(graph)
    steps = []
    for step in result.steps[:base]:
        residual.push(step.path, step.units)
        steps.append(Marked("prefix", step))
    for order, raw in enumerate(manual, 1):
        try:
            step = trial_step(graph, residual, raw)
        except InputError as exc:
            raise InputError(f"第 {order} 步试走无效：{exc}") from exc
        residual.push(step.path, step.units)
        steps.append(Marked("manual", step))
    history = []
    _, side = advance(residual, graph, 0, history)
    steps += [Marked("auto", step) for step in history]
    return Branch(base, len(manual), side, tuple(steps))


def branch_frame(graph, branch, index):
    value, flow = prefix(graph, branch, index)
    return {"index": index, "base": branch.base, "manual": branch.manual,
            "value": value, "flow": flow, "final": index == len(branch.steps),
            "total_steps": len(branch.steps),
            "step": branch.steps[index - 1].describe() if index else None,
            "cut": cut(graph, branch.source_side)}
