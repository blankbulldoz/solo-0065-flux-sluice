from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Edge:
    id: str
    tail: str
    head: str
    capacity: int


@dataclass(frozen=True)
class Graph:
    name: str
    source: str
    sink: str
    nodes: tuple[str, ...]
    edges: tuple[Edge, ...]

    def document(self):
        return {"name": self.name, "source": self.source, "sink": self.sink,
                "nodes": list(self.nodes), "edges": [asdict(e) for e in self.edges]}

    def topology(self):
        return self.source, self.sink, self.nodes, tuple((e.id, e.tail, e.head) for e in self.edges)
