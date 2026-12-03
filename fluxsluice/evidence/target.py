from ..engine.replay import prefix
from ..graph.fields import MAX_CAPACITY, integer
from .cuts import cut


def evaluate(graph, result, step, source_side, requested):
    integer(requested, 0, 180 * MAX_CAPACITY, "目标输送量")
    lower, _ = prefix(graph, result, step)
    upper = cut(graph, source_side)["capacity"]
    status = "reached" if lower >= requested else "impossible" if upper < requested else "open"
    return {"requested": requested, "step": step, "lower": lower, "upper": upper, "status": status}
