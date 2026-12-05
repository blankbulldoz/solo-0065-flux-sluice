from dataclasses import dataclass

from .errors import InputError
from .fields import MAX_CAPACITY, fields, identifier, integer


@dataclass(frozen=True)
class Receiver:
    node: str
    guarantee: int
    limit: int

    @property
    def demand(self):
        return self.limit - self.guarantee


def compile_receivers(graph, raw):
    if not isinstance(raw, list) or not 1 <= len(raw) <= len(graph.nodes) - 1:
        raise InputError(f"接收端数须为 1 至 {len(graph.nodes) - 1}")
    receivers = {}
    for item in raw:
        fields(item, "node guarantee limit", "接收端")
        node = identifier(item["node"], "接收端节点")
        if node == graph.source or node not in graph.nodes:
            raise InputError(f"接收端 {node} 须为源点以外的图内节点")
        guarantee = integer(item["guarantee"], 0, MAX_CAPACITY, "保底")
        limit = integer(item["limit"], 0, MAX_CAPACITY, "期望上限")
        if guarantee > limit:
            raise InputError(f"接收端 {node} 的保底不能超过期望上限")
        if node in receivers:
            raise InputError(f"接收端 {node} 重复")
        receivers[node] = Receiver(node, guarantee, limit)
    return tuple(receivers[key] for key in sorted(receivers))
