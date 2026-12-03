from ..graph.fields import integer
from .residual import Residual


def prefix(graph, result, index):
    integer(index, 0, len(result.steps), "回放步数")
    residual = Residual(graph)
    value = 0
    for step in result.steps[:index]:
        residual.push(step.path, step.units)
        value += step.units
    return value, residual.flow


def frame(graph, result, index):
    value, flow = prefix(graph, result, index)
    return {"index": index, "value": value, "flow": flow, "final": index == len(result.steps),
            "total_steps": len(result.steps),
            "step": result.steps[index - 1].describe() if index else None}
