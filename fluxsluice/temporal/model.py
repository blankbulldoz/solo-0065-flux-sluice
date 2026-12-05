"""离散时段（时间展开）送达求解。

口径见 README「离散时段送达」一节：

- 每个原边有固定正整数通行耗时 ``transit``，发运计划 ``schedule`` 中每个发运时刻
  拥有独立的整数容量。
- 时刻按整数离散编号 ``0..deadline``，恰好在 ``deadline`` 到达的流计入送达。
- 中间节点（及源点）的持有弧容量等于该节点库存上限；未给上限视为无限。
- 同一时刻到达的流可以在同一时刻继续发运（时间展开图中 arrival 与 departure
  落在同一个 ``(node, time)`` 节点）。
- 汇点是累计终点：到达汇点的流立即进入超级汇，不再从汇点原边发出。
"""

from dataclasses import dataclass
from hashlib import sha256
import json

PLAN_FORMAT = "fluxsluice-temporal-plan/1"
CERT_FORMAT = "fluxsluice-temporal-cert/1"

MAX_DEADLINE = 10_000
MAX_TIME = 10_000
MAX_TRANSIT = 1_000_000
MAX_SUPPLY = 10**12
MAX_STORAGE = 10**12
# 超过任何可行送达量的网络容量，用于无限库存与汇点累计弧。
INF_CAP = 10**30


def canonical(document):
    return json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def digest(document):
    return sha256(canonical(document)).hexdigest()


@dataclass(frozen=True)
class Shift:
    time: int
    capacity: int


@dataclass(frozen=True)
class TimedEdge:
    id: str
    tail: str
    head: str
    transit: int
    shifts: tuple[Shift, ...]

    def arrival(self, shift):
        return shift.time + self.transit


@dataclass(frozen=True)
class TemporalPlan:
    name: str
    source: str
    sink: str
    nodes: tuple[str, ...]
    deadline: int
    supply: int
    storage: dict[str, int]
    edges: tuple[TimedEdge, ...]

    def storage_cap(self, node):
        """节点库存上限；未配置返回 None（无限）。"""
        return self.storage.get(node)

    def nonzero_shift_count(self):
        return sum(1 for edge in self.edges for shift in edge.shifts if shift.capacity > 0)

    def usable(self, edge, shift):
        return edge.arrival(shift) <= self.deadline

    def document(self):
        storage = {node: self.storage[node] for node in sorted(self.storage)}
        return {
            "format": PLAN_FORMAT,
            "name": self.name,
            "source": self.source,
            "sink": self.sink,
            "nodes": list(self.nodes),
            "deadline": self.deadline,
            "supply": self.supply,
            "storage": storage,
            "edges": [
                {
                    "id": edge.id,
                    "tail": edge.tail,
                    "head": edge.head,
                    "transit": edge.transit,
                    "schedule": [{"time": s.time, "capacity": s.capacity} for s in edge.shifts],
                }
                for edge in self.edges
            ],
        }

    def plan_id(self):
        return digest(self.document())
