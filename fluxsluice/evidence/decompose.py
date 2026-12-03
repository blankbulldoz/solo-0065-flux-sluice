from .balance import conserved_value
from .trails import outgoing_edges, positive_cycle, positive_path


def remove(edges, remaining, limit):
    units = min(limit, *(remaining[edge.id] for edge in edges))
    for edge in edges:
        remaining[edge.id] -= units
    return {"edges": [edge.id for edge in edges], "units": units}


def decompose(graph, flow):
    value = conserved_value(graph, flow)
    outstanding = value
    remaining = dict(flow)
    outgoing = outgoing_edges(graph)
    paths = []
    cycles = []
    while outstanding:
        path = positive_path(outgoing, remaining, graph.source, graph.sink)
        part = remove(path, remaining, outstanding)
        outstanding -= part["units"]
        paths.append(part)
    while (seed := next((e for e in graph.edges if remaining[e.id]), None)) is not None:
        cycle = positive_cycle(outgoing, remaining, seed.tail)
        cycles.append(remove(cycle, remaining, remaining[cycle[0].id]))
    return {"value": value, "paths": paths, "cycles": cycles}
