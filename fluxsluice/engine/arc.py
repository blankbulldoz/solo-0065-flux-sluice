from dataclasses import dataclass

from ..graph.model import Edge


@dataclass(frozen=True)
class Arc:
    edge: Edge
    direction: int

    @property
    def tail(self):
        return self.edge.tail if self.direction == 1 else self.edge.head

    @property
    def head(self):
        return self.edge.head if self.direction == 1 else self.edge.tail

    def remaining(self, flow):
        used = flow[self.edge.id]
        return self.edge.capacity - used if self.direction == 1 else used

    def describe(self):
        return {"edge": self.edge.id, "direction": self.direction, "tail": self.tail, "head": self.head}
