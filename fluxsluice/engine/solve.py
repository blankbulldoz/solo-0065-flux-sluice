from .residual import Residual
from .search import explore, path_to
from .steps import Solution, Step


def advance(residual, graph, value, history):
    while True:
        parents = explore(residual, graph.source, graph.sink)
        path = path_to(parents, graph.sink)
        if not path:
            return value, tuple(sorted(parents))
        units = min(arc.remaining(residual.flow) for arc in path)
        residual.push(path, units)
        value += units
        history.append(Step(units, path))


def solve(graph):
    residual = Residual(graph)
    history = []
    value, side = advance(residual, graph, 0, history)
    return Solution(value, residual.flow, side, tuple(history))
