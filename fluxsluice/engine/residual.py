from .arc import Arc


class Residual:
    def __init__(self, graph, seed=None):
        self.flow = {edge.id: 0 for edge in graph.edges} if seed is None else dict(seed)
        self.outgoing = {vertex: [] for vertex in graph.nodes}
        for edge in graph.edges:
            for direction in (1, -1):
                arc = Arc(edge, direction)
                self.outgoing[arc.tail].append(arc)

    def from_node(self, node):
        return (arc for arc in self.outgoing[node] if arc.remaining(self.flow) > 0)

    def push(self, path, units):
        for arc in path:
            self.flow[arc.edge.id] += arc.direction * units
