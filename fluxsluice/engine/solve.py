from .residual import Residual
from .search import explore, path_to
from .steps import Solution, Step


def advance(graph, residual, history, value):
    while True:
        parents = explore(residual, graph.source, graph.sink)
        path = path_to(parents, graph.sink)
        if not path:
            return Solution(value, residual.flow, tuple(sorted(parents)), tuple(history))
        units = min(arc.remaining(residual.flow) for arc in path)
        residual.push(path, units)
        value += units
        history.append(Step(units, path))


def solve(graph):
    return advance(graph, Residual(graph), [], 0)
